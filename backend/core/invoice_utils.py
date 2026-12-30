"""
Decimal-safe invoice arithmetic & ReportLab PDF generator for BrixelLabs CRM.
- Zero floating-point math: all calculations use Decimal with ROUND_HALF_UP.
- Professional branded PDF (#0A1E2B deep navy, #2DD8C9 teal, white) pulling totals
  directly from the database record so PDF totals always match DB totals.
- Never embeds private notes, credentials, or payment card details.
"""

import html as html_lib
import io
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

TWO_PLACES = Decimal('0.01')
MAX_MONETARY_AMOUNT = Decimal('9999999999.99')  # Fits DecimalField(max_digits=12, decimal_places=2)


def q2(value):
    """Quantize a Decimal cleanly to 2 decimal places using ROUND_HALF_UP."""
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _parse_finite_decimal(raw_value, label):
    if isinstance(raw_value, bool):
        raise ValueError(f"{label} must be a valid number.")
    try:
        dec = Decimal(str(raw_value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{label} must be a valid number.")
    if not dec.is_finite():
        raise ValueError(f"{label} must be a finite number.")
    return dec


def compute_invoice_totals(raw_items, discount_percent=Decimal('0'), tax_percent=Decimal('0')):
    """
    Recomputes invoice line items, subtotal, discount, tax, and total strictly server-side
    using Decimal arithmetic.
    Raises ValueError on malformed, negative, or out-of-range inputs.
    """
    if not isinstance(raw_items, list) or len(raw_items) == 0:
        raise ValueError("Invoice must include at least one line item.")
    if len(raw_items) > 100:
        raise ValueError("Invoice cannot contain more than 100 line items.")

    disc_pct = q2(_parse_finite_decimal(
        discount_percent if discount_percent not in (None, '') else '0',
        "Discount percentage",
    ))
    tax_pct = q2(_parse_finite_decimal(
        tax_percent if tax_percent not in (None, '') else '0',
        "Tax percentage",
    ))

    if disc_pct < Decimal('0') or disc_pct > Decimal('100'):
        raise ValueError("Discount percentage must be between 0 and 100.")
    if tax_pct < Decimal('0') or tax_pct > Decimal('100'):
        raise ValueError("Tax percentage must be between 0 and 100.")

    cleaned_items = []
    subtotal = Decimal('0.00')

    for idx, entry in enumerate(raw_items, start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"Line item #{idx} must be an object.")
        desc = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(entry.get('description') or '')).strip()
        if len(desc) < 1:
            raise ValueError(f"Line item #{idx} requires a description.")
        qty = _parse_finite_decimal(entry.get('quantity'), f"Line item #{idx} quantity")
        rate = _parse_finite_decimal(entry.get('rate'), f"Line item #{idx} rate")

        if qty <= Decimal('0'):
            raise ValueError(f"Line item #{idx} quantity must be greater than zero.")
        if rate < Decimal('0'):
            raise ValueError(f"Line item #{idx} rate cannot be negative.")
        if qty > MAX_MONETARY_AMOUNT or rate > MAX_MONETARY_AMOUNT:
            raise ValueError(f"Line item #{idx} quantity and rate exceed the maximum supported amount.")

        # Keep full input precision during multiplication, then ROUND_HALF_UP line total to 2 dp
        raw_line = qty * rate
        if not raw_line.is_finite() or raw_line > MAX_MONETARY_AMOUNT:
            raise ValueError(f"Line item #{idx} amount exceeds the maximum supported invoice total.")
        line_amount = q2(raw_line)
        subtotal = q2(subtotal + line_amount)
        if subtotal > MAX_MONETARY_AMOUNT:
            raise ValueError("Invoice subtotal exceeds the maximum supported amount.")

        qty_display = str(qty.normalize()) if qty % 1 else str(qty.quantize(Decimal('0.01')))
        rate_display = str(q2(rate)) if rate == q2(rate) else str(rate.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP).normalize())
        cleaned_items.append({
            'description': desc[:255],
            'quantity': qty_display,
            'rate': rate_display,
            'amount': str(line_amount),
        })

    discount_amount = q2(subtotal * (disc_pct / Decimal('100')))
    taxable_base = q2(max(Decimal('0.00'), subtotal - discount_amount))
    tax_amount = q2(taxable_base * (tax_pct / Decimal('100')))
    total = q2(taxable_base + tax_amount)
    if total > MAX_MONETARY_AMOUNT:
        raise ValueError("Invoice total exceeds the maximum supported amount.")

    return {
        'line_items': cleaned_items,
        'subtotal': subtotal,
        'discount_percent': disc_pct,
        'discount_amount': discount_amount,
        'tax_percent': tax_pct,
        'tax_amount': tax_amount,
        'total': total,
    }


def _passes_luhn(digits):
    total = 0
    reverse_digits = digits[::-1]
    for i, ch in enumerate(reverse_digits):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def contains_possible_card_number(text):
    """
    Blocks accidental entry of payment card numbers (13-19 digits passing Luhn)
    inside manual payment references or notes.
    """
    if not text:
        return False
    for match in re.finditer(r'(?<!\d)(?:\d[ -]?){13,19}(?!\d)', str(text)):
        digits = re.sub(r'\D', '', match.group(0))
        if 13 <= len(digits) <= 19 and _passes_luhn(digits):
            return True
    return False


def generate_invoice_pdf_bytes(invoice):
    """
    Generates a clean, professional BrixelLabs-branded PDF bytes buffer using ReportLab.
    Pulls all totals directly from the saved CRMInvoice DB record.
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

    NAVY = colors.HexColor('#0A1E2B')
    TEAL = colors.HexColor('#2DD8C9')
    SLATE = colors.HexColor('#475569')
    LIGHT_BG = colors.HexColor('#F1F5F9')
    BORDER = colors.HexColor('#CBD5E1')

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Invoice {invoice.invoice_number}",
        author="BrixelLabs",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('InvBrand', parent=styles['Heading1'], textColor=TEAL, fontSize=18, leading=22, spaceAfter=2)
    sub_style = ParagraphStyle('InvSub', parent=styles['Normal'], textColor=colors.white, fontSize=9, leading=12)
    meta_style = ParagraphStyle('InvMeta', parent=styles['Normal'], textColor=colors.HexColor('#E2E8F0'), fontSize=9, leading=13, alignment=2)
    h2_style = ParagraphStyle('InvH2', parent=styles['Heading2'], textColor=NAVY, fontSize=10, leading=14, spaceBefore=12, spaceAfter=4)
    normal_style = ParagraphStyle('InvBody', parent=styles['Normal'], textColor=NAVY, fontSize=9, leading=13)
    muted_style = ParagraphStyle('InvMuted', parent=styles['Normal'], textColor=SLATE, fontSize=8, leading=11)

    def _safe_p(text):
        return html_lib.escape(html_lib.unescape(str(text or '')))

    elements = []

    # Branded Navy Header
    header_data = [[
        [
            Paragraph("BRIXELLABS", title_style),
            Paragraph("Design &middot; Build &middot; Automate", sub_style),
        ],
        [
            Paragraph(f"<b>INVOICE:</b> {_safe_p(invoice.invoice_number)}", meta_style),
            Paragraph(f"<b>Status:</b> {_safe_p(invoice.status)}", meta_style),
            Paragraph(f"<b>Issue Date:</b> {invoice.issue_date.isoformat()}", meta_style),
            Paragraph(f"<b>Due Date:</b> {invoice.due_date.isoformat()}", meta_style),
        ],
    ]]
    header_tbl = Table(header_data, colWidths=[95 * mm, 79 * mm])
    header_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), NAVY),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 12),
        ('RIGHTPADDING', (0, 0), (-1, -1), 12),
        ('TOPPADDING', (0, 0), (-1, -1), 12),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 12),
    ]))
    elements.append(header_tbl)
    elements.append(Spacer(1, 8 * mm))

    # Bill To & References
    client_name = invoice.client.company_name or invoice.client.contact_name
    client_contact = invoice.client.contact_name
    bill_lines = f"<b>{_safe_p(client_name)}</b>"
    if client_contact and client_contact != client_name:
        bill_lines += f"<br/>Attn: {_safe_p(client_contact)}"
    if invoice.recipient_email or invoice.client.email:
        bill_lines += f"<br/>{_safe_p(invoice.recipient_email or invoice.client.email)}"
    if invoice.client.country:
        bill_lines += f"<br/>{_safe_p(invoice.client.country)}"

    ref_lines = f"<b>Currency:</b> {_safe_p(invoice.currency)}"
    if invoice.project:
        ref_lines += f"<br/><b>Project:</b> {_safe_p(invoice.project.name)}"
    if invoice.deal:
        ref_lines += f"<br/><b>Deal:</b> {_safe_p(invoice.deal.title)}"

    meta_grid = Table([
        [Paragraph("BILL TO", h2_style), Paragraph("DETAILS", h2_style)],
        [Paragraph(bill_lines, normal_style), Paragraph(ref_lines, normal_style)],
    ], colWidths=[95 * mm, 79 * mm])
    meta_grid.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    elements.append(meta_grid)
    elements.append(Spacer(1, 6 * mm))

    # Line Items Table
    item_rows = [['Description', 'Qty', f'Rate ({invoice.currency})', f'Amount ({invoice.currency})']]
    for item in (invoice.line_items or []):
        item_rows.append([
            Paragraph(_safe_p(item.get('description', '')), normal_style),
            str(item.get('quantity', '0')),
            f"{Decimal(str(item.get('rate', '0'))):,.2f}",
            f"{Decimal(str(item.get('amount', '0'))):,.2f}",
        ])

    items_tbl = Table(item_rows, colWidths=[94 * mm, 20 * mm, 30 * mm, 30 * mm], repeatRows=1)
    items_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BG),
        ('TEXTCOLOR', (0, 0), (-1, 0), NAVY),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
        ('GRID', (0, 0), (-1, -1), 0.5, BORDER),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    elements.append(items_tbl)
    elements.append(Spacer(1, 5 * mm))

    # Totals Summary (read strictly from DB record)
    totals_rows = [
        ['Subtotal', f"{invoice.currency} {invoice.subtotal:,.2f}"],
    ]
    if invoice.discount_amount > Decimal('0.00') or invoice.discount_percent > Decimal('0.00'):
        totals_rows.append([f'Discount ({invoice.discount_percent}%)', f"- {invoice.currency} {invoice.discount_amount:,.2f}"])
    if invoice.tax_amount > Decimal('0.00') or invoice.tax_percent > Decimal('0.00'):
        totals_rows.append([f'Tax ({invoice.tax_percent}%)', f"{invoice.currency} {invoice.tax_amount:,.2f}"])
    totals_rows.extend([
        ['Total', f"{invoice.currency} {invoice.total:,.2f}"],
        ['Paid Amount', f"{invoice.currency} {invoice.paid_amount:,.2f}"],
        ['Balance Due', f"{invoice.currency} {invoice.balance:,.2f}"],
    ])

    totals_tbl = Table(totals_rows, colWidths=[45 * mm, 42 * mm], hAlign='RIGHT')
    totals_tbl.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('LINEABOVE', (0, -3), (-1, -3), 1, NAVY),
        ('FONTNAME', (0, -3), (-1, -3), 'Helvetica-Bold'),
        ('BACKGROUND', (0, -1), (-1, -1), NAVY),
        ('TEXTCOLOR', (0, -1), (-1, -1), TEAL),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    elements.append(totals_tbl)

    # Recorded Manual Payments (if any)
    payments = list(invoice.payments.order_by('payment_date', 'created_at'))
    if payments:
        elements.append(Spacer(1, 6 * mm))
        elements.append(Paragraph("RECORDED PAYMENTS", h2_style))
        pay_rows = [['Date', 'Method', 'Reference', f'Amount ({invoice.currency})']]
        for p in payments:
            pay_rows.append([
                p.payment_date.isoformat(),
                Paragraph(_safe_p(p.method), normal_style),
                Paragraph(_safe_p(p.reference or '—'), normal_style),
                f"{p.amount:,.2f}",
            ])
        pay_tbl = Table(pay_rows, colWidths=[28 * mm, 52 * mm, 56 * mm, 38 * mm])
        pay_tbl.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BG),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('ALIGN', (3, 0), (3, -1), 'RIGHT'),
            ('GRID', (0, 0), (-1, -1), 0.5, BORDER),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        elements.append(pay_tbl)

    if invoice.notes:
        elements.append(Spacer(1, 6 * mm))
        elements.append(Paragraph("NOTES &amp; PAYMENT TERMS", h2_style))
        elements.append(Paragraph(_safe_p(invoice.notes).replace('\n', '<br/>'), muted_style))

    elements.append(Spacer(1, 10 * mm))
    elements.append(Paragraph(
        "BrixelLabs &middot; Faisalabad, Punjab, Pakistan &middot; brixellabs@gmail.com &middot; https://www.brixellabs.com/<br/>"
        "Please settle invoices only via agreed bank transfer channels. Do not email payment card details.",
        muted_style,
    ))

    doc.build(elements)
    pdf_bytes = buf.getvalue()
    buf.close()
    return pdf_bytes
