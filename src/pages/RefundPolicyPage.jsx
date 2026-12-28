import React, { useEffect } from 'react';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import { faArrowLeft } from '@fortawesome/free-solid-svg-icons';
import { motion } from 'framer-motion';

const BulletList = ({ items }) => (
  <ul className="list-disc pl-5 space-y-1.5 text-slate-300">
    {items.map((item, idx) => (
      <li key={idx}>{item}</li>
    ))}
  </ul>
);

const SubHeading = ({ children }) => (
  <h3 className="text-base sm:text-lg font-semibold text-cyan-300 pt-2">
    {children}
  </h3>
);

const DataTable = ({ headers, rows }) => (
  <div className="overflow-x-auto rounded-xl border border-slate-800/90 bg-[#061523]/70 my-3">
    <table className="w-full text-left border-collapse text-sm">
      <thead>
        <tr className="border-b border-slate-800 bg-[#091e30]/90">
          {headers.map((header, idx) => (
            <th key={idx} className="px-4 py-3 font-semibold text-white">
              {header}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, rIdx) => (
          <tr key={rIdx} className="border-b border-slate-800/60 last:border-b-0">
            {row.map((cell, cIdx) => (
              <td
                key={cIdx}
                className={`px-4 py-2.5 ${cIdx === 1 ? 'text-cyan-300 font-semibold font-mono' : 'text-slate-300'}`}
              >
                {cell}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

export const RefundPolicyPage = ({ navigate }) => {
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
    document.title = 'Refund & Cancellation Policy | BrixelLabs';
  }, []);

  const sections = [
    {
      id: 'introduction',
      title: '1. Introduction',
      content: (
        <>
          <p>At Brixellabs, we are committed to providing professional software development, digital solutions, and technology services to clients worldwide.</p>
          <p>Our services involve customized planning, design, development, technical implementation, and dedicated project resources.</p>
          <p>Because each project is tailored to the client&apos;s specific requirements, our Refund &amp; Cancellation Policy establishes clear conditions for cancellations, refunds, project suspensions, and payment obligations.</p>
          <p>By purchasing or engaging our services, you acknowledge and agree to this policy, subject to applicable laws and mandatory consumer rights.</p>
          <p>
            This policy should be read together with our{' '}
            <button
              type="button"
              onClick={() => navigate('/terms-of-service')}
              className="text-cyan-400 underline hover:text-cyan-300 cursor-pointer"
            >
              Terms &amp; Conditions
            </button>{' '}
            and the relevant project proposal or Statement of Work (SOW).
          </p>
        </>
      )
    },
    {
      id: 'pricing-engagement',
      title: '2. Project Pricing and Minimum Engagement',
      content: (
        <>
          <p>The minimum international project engagement at Brixellabs starts at USD $500.</p>
          <p>Our indicative starting prices include:</p>
          <DataTable
            headers={['Service', 'Starting Price']}
            rows={[
              ['Basic Landing Page', 'USD $500'],
              ['Business Website', 'USD $800'],
              ['E-commerce Website', 'USD $1,200'],
              ['Custom Web Application', 'USD $2,000'],
              ['AI Automation / Chatbot', 'USD $1,000'],
              ['AI-powered Software / SaaS', 'USD $3,000+'],
              ['Mobile Application', 'USD $2,500+'],
            ]}
          />
          <p>These are indicative starting prices. Final project costs depend on approved requirements, technical complexity, features, integrations, and development effort.</p>
          <p>Refund calculations are based on the actual agreed project price and payments, not the indicative starting prices.</p>
        </>
      )
    },
    {
      id: 'payment-structure',
      title: '3. Payment Structure',
      content: (
        <>
          <p>Unless otherwise agreed in writing, Brixellabs follows this standard payment structure:</p>
          <DataTable
            headers={['Payment Stage', 'Amount']}
            rows={[
              ['Initial Advance Payment', '50%'],
              ['Development Milestone Payment', '30%'],
              ['Final Payment Before Handover', '20%'],
            ]}
          />
          <p>The initial advance payment confirms the project booking and allows Brixellabs to allocate resources, begin planning, and initiate development.</p>
          <p>The milestone payment is due according to the agreed development schedule.</p>
          <p>The final payment must be settled before final delivery, source-code transfer, or handover of agreed ownership rights.</p>
          <p>Alternative payment arrangements may be agreed upon in writing.</p>
        </>
      )
    },
    {
      id: 'general-refund-policy',
      title: '4. General Refund Policy',
      content: (
        <>
          <p>Brixellabs provides customized professional services rather than standardized physical products.</p>
          <p>Therefore, refunds are assessed according to:</p>
          <BulletList items={[
            'Work completed.',
            'Development progress.',
            'Approved milestones.',
            'Resources already allocated.',
            'Services already performed.',
            'Non-refundable third-party expenses.',
            'The applicable project agreement.',
            'Mandatory legal requirements.',
          ]} />
          <p>Payments for services already performed or milestones completed and accepted are generally non-refundable, except where a refund is required by applicable law or the project agreement.</p>
          <p>Payments for services that have not yet been performed may be eligible for a full or partial refund, depending on the circumstances.</p>
          <p>No provision of this policy removes any mandatory refund or consumer rights available under applicable law.</p>
        </>
      )
    },
    {
      id: 'advance-payment',
      title: '5. Advance Payment and Refund Conditions',
      content: (
        <>
          <p>The standard initial advance payment is 50% of the agreed project cost.</p>

          <SubHeading>5.1 Before Project Commencement</SubHeading>
          <p>If a client requests cancellation after making the advance payment but before Brixellabs has commenced any project-specific work, Brixellabs will review the cancellation request.</p>
          <p>Any refund will be calculated after accounting for legitimate, documented, non-recoverable costs or commitments already incurred, where legally permitted.</p>

          <SubHeading>5.2 After Project Commencement</SubHeading>
          <p>Once project-specific work has started, the advance payment may cover:</p>
          <BulletList items={[
            'Requirement analysis.',
            'Project planning.',
            'Technical research.',
            'UI/UX design.',
            'Architecture and setup.',
            'Development preparation.',
            'Initial implementation.',
            'Resource allocation and committed expenses.',
          ]} />
          <p>If the client cancels after work has started, the value of completed work and applicable committed expenses will be deducted from amounts paid.</p>
          <p>Any remaining refundable balance will be determined according to this policy and applicable law.</p>

          <SubHeading>5.3 No Automatic Forfeiture</SubHeading>
          <p>An advance payment is not automatically forfeited merely because a project is cancelled.</p>
          <p>Brixellabs will assess the work performed, contractual commitments, and applicable legal requirements before determining any refund or outstanding balance.</p>
        </>
      )
    },
    {
      id: 'client-cancellation',
      title: '6. Client-Initiated Project Cancellation',
      content: (
        <>
          <p>Clients may request cancellation of their projects by sending a written request to:</p>
          <p>
            Email:{' '}
            <a href="mailto:brixellabs@gmail.com" className="text-cyan-400 underline hover:text-cyan-300">
              brixellabs@gmail.com
            </a>
          </p>
          <p>The cancellation request should include:</p>
          <BulletList items={[
            'Client name.',
            'Project name or reference.',
            'Original invoice details.',
            'Reason for cancellation.',
            'Relevant payment information.',
          ]} />
          <p>Upon receiving the request, Brixellabs will review the current project status and calculate the financial settlement.</p>
          <p>The client remains responsible for:</p>
          <BulletList items={[
            'Completed work.',
            'Work performed up to the cancellation date.',
            'Approved milestones.',
            'Non-cancellable third-party expenses.',
            'Other agreed and legally recoverable costs.',
          ]} />
          <p>Any refundable balance will be communicated to the client.</p>
        </>
      )
    },
    {
      id: 'cancellation-during-development',
      title: '7. Cancellation During Project Development',
      content: (
        <>
          <p>If a client cancels a project while it is marked as:</p>
          <BulletList items={[
            'In Progress.',
            'Under Development.',
            'Design in Progress.',
            'Testing.',
            'Awaiting Client Approval.',
            'Deployment in Progress.',
          ]} />
          <p>Brixellabs will assess the actual work completed up to the cancellation date.</p>
          <p>The refund calculation may consider:</p>
          <BulletList items={[
            'Completed design work.',
            'Developed features.',
            'Backend and frontend implementation.',
            'Database configuration.',
            'API integrations.',
            'Testing activities.',
            'Project documentation.',
            'Other completed services.',
          ]} />
          <p>The value of completed work and applicable committed expenses will be deducted from payments received, subject to the agreement and applicable law.</p>
          <p>If the value of completed work exceeds the amount already paid, the client may be required to settle the outstanding contractual balance, to the extent legally recoverable.</p>
        </>
      )
    },
    {
      id: 'milestone-refunds',
      title: '8. Milestone-Based Refunds',
      content: (
        <>
          <p>For projects divided into multiple milestones, payments are associated with the agreed development stages.</p>
          <p>Each milestone may include specific deliverables and acceptance requirements.</p>
          <p>The following principles apply:</p>
          <BulletList items={[
            'Completed and accepted milestones are generally non-refundable, subject to applicable law.',
            'Unperformed milestone work may be eligible for a refund.',
            'Partially completed milestones will be assessed according to the actual work performed.',
            'Additional approved expenses may be deducted where legally permitted.',
            'Disputed milestone payments will be reviewed against the project agreement and available work records.',
          ]} />
        </>
      )
    },
    {
      id: 'project-delays',
      title: '9. Project Delays and Refund Eligibility',
      content: (
        <>
          <p>Brixellabs makes reasonable efforts to meet agreed project timelines.</p>
          <p>However, development schedules may be affected by:</p>
          <BulletList items={[
            'Changes in requirements.',
            'Delayed client feedback.',
            'Missing materials.',
            'Third-party API or platform issues.',
            'Hosting and infrastructure problems.',
            'Technical dependencies.',
            'Unexpected development challenges.',
            'Events beyond reasonable control.',
          ]} />
          <p>A delay does not automatically entitle a client to a full refund.</p>
          <p>If Brixellabs is responsible for a material delay or cannot reasonably complete the agreed services, both parties will attempt to agree on an appropriate solution.</p>
          <p>Depending on the circumstances, this may include:</p>
          <BulletList items={[
            'A revised delivery timeline.',
            'An adjusted project scope.',
            'Alternative deliverables.',
            'Partial cancellation.',
            'A refund for services not performed.',
          ]} />
          <p>Any mandatory legal rights remain unaffected.</p>
        </>
      )
    },
    {
      id: 'inactivity-abandoned',
      title: '10. Client Inactivity and Abandoned Projects',
      content: (
        <>
          <p>Brixellabs requires reasonable communication and cooperation from clients throughout the development process.</p>

          <SubHeading>10.1 Initial Inactivity</SubHeading>
          <p>If a client fails to respond to important project communications for 15 consecutive calendar days, Brixellabs may issue a written inactivity notice.</p>

          <SubHeading>10.2 Extended Inactivity</SubHeading>
          <p>If the client does not respond within a further 15 calendar days, Brixellabs may classify the project as inactive and temporarily suspend development.</p>

          <SubHeading>10.3 Project Resumption</SubHeading>
          <p>Resuming an inactive project may require:</p>
          <BulletList items={[
            'Confirmation of availability.',
            'Updated project requirements.',
            'A revised delivery schedule.',
            'Settlement of outstanding invoices.',
            'Reassessment of technical dependencies.',
            'A reasonable resumption fee, if disclosed and agreed before work resumes.',
          ]} />

          <SubHeading>10.4 Abandoned Projects</SubHeading>
          <p>If a client remains unresponsive for 60 consecutive calendar days despite reasonable written attempts to contact them, Brixellabs may initiate project termination in accordance with its Terms &amp; Conditions.</p>
          <p>Refund eligibility will be assessed according to the actual work completed, outstanding obligations, committed expenses, and applicable law.</p>
          <p>Client inactivity alone does not automatically make all previously received payments non-refundable.</p>
        </>
      )
    },
    {
      id: 'brixellabs-cancellation',
      title: '11. Brixellabs-Initiated Cancellation',
      content: (
        <>
          <p>Brixellabs reserves the right to suspend or terminate a project where:</p>
          <BulletList items={[
            'The client repeatedly fails to make agreed payments.',
            'The client requests unlawful or unethical activities.',
            'The client materially breaches the project agreement.',
            'Required cooperation is not provided despite reasonable notices.',
            'The project becomes technically or legally impractical.',
            'Unforeseen circumstances prevent continued delivery.',
          ]} />
          <p>Where possible, Brixellabs will provide written notice and an opportunity to resolve the issue.</p>
          <p>If Brixellabs terminates a project without client breach or another contractual justification, payments for services not performed will be handled according to the project agreement and applicable law.</p>
          <p>Where a refund is due, it will be calculated fairly based on completed work and outstanding obligations.</p>
        </>
      )
    },
    {
      id: 'third-party-expenses',
      title: '12. Non-Refundable Third-Party Expenses',
      content: (
        <>
          <p>Certain project expenses may be non-refundable because they are purchased or committed specifically for the client&apos;s project.</p>
          <p>These may include:</p>
          <BulletList items={[
            'Domain registration.',
            'Hosting and cloud services.',
            'Premium plugins.',
            'Software licences.',
            'Paid themes.',
            'Stock images and fonts.',
            'API credits.',
            'Third-party subscriptions.',
            'External development tools.',
            'Payment processing charges.',
            'Other approved external services.',
          ]} />
          <p>Such expenses may be excluded from refunds where they have actually been incurred, are non-recoverable, and their deduction is permitted by applicable law.</p>
          <p>Where possible, transferable licences, unused credits, or refundable third-party subscriptions will be considered in the final settlement.</p>
        </>
      )
    },
    {
      id: 'final-delivery',
      title: '13. Final Delivery and Refund Requests',
      content: (
        <>
          <p>Once a project has been completed and delivered, the client should review the deliverables against the approved project specifications.</p>
          <p>If the client identifies an issue, it should be reported in writing within the applicable review period.</p>
          <p>A completed project does not automatically qualify for a refund merely because the client changes their mind or decides not to use the delivered solution.</p>
          <p>However, if Brixellabs fails to provide material agreed deliverables or a valid contractual remedy is otherwise available, the issue will be reviewed and an appropriate solution considered.</p>
          <p>Possible remedies may include:</p>
          <BulletList items={[
            'Defect correction.',
            'Additional agreed adjustments.',
            'Partial refund.',
            'Other appropriate contractual remedies.',
          ]} />
          <p>Mandatory legal rights remain unaffected.</p>
        </>
      )
    },
    {
      id: 'defect-correction',
      title: '14. Defect Correction and Post-Delivery Support',
      content: (
        <>
          <p>Unless otherwise agreed, Brixellabs provides a 30-calendar-day post-delivery defect correction period.</p>
          <p>This period covers reproducible defects directly attributable to the delivered custom work and falling within the approved project scope.</p>
          <p>It does not automatically cover:</p>
          <BulletList items={[
            'New features.',
            'Additional functionality.',
            'Major redesigns.',
            'Unauthorized modifications.',
            'Third-party service interruptions.',
            "Hosting failures outside Brixellabs' control.",
            'Client misuse or improper configuration.',
            'New requirements introduced after approval.',
          ]} />
          <p>Valid defects will be reviewed and addressed through reasonable corrective efforts.</p>
          <p>This defect correction period is not an automatic refund period and does not replace any applicable statutory warranty or consumer rights.</p>
        </>
      )
    },
    {
      id: 'revision-requests',
      title: '15. Revision Requests Are Not Refund Requests',
      content: (
        <>
          <p>Clients are encouraged to use their included revision rounds to request adjustments to agreed deliverables.</p>
          <p>Unless otherwise specified, the standard project agreement includes up to two reasonable revision rounds per approved design or milestone.</p>
          <p>Minor changes within the agreed scope may be handled through the included revisions.</p>
          <p>New features, major design changes, additional pages, new integrations, or substantial redevelopment may require additional payment.</p>
          <p>A disagreement over an out-of-scope change does not automatically qualify for a refund.</p>
        </>
      )
    },
    {
      id: 'non-refundable',
      title: '16. Non-Refundable Situations',
      content: (
        <>
          <p>Subject to applicable law, the following situations generally do not qualify for an automatic refund:</p>
          <BulletList items={[
            'The client changes their mind after customized work has been performed.',
            'The client decides not to use the delivered project.',
            'The client fails to provide required materials or feedback.',
            'The client delays project approvals.',
            'The client requests features outside the approved scope.',
            'The client encounters issues caused by unauthorized modifications.',
            'The client experiences independent third-party service interruptions.',
            'The client fails to meet their contractual responsibilities.',
            'The client cancels after accepting completed deliverables.',
          ]} />
          <p>Each request will still be assessed individually where relevant.</p>
        </>
      )
    },
    {
      id: 'request-procedure',
      title: '17. Refund Request Procedure',
      content: (
        <>
          <p>All refund requests must be submitted in writing to:</p>
          <div className="rounded-xl border border-slate-800/90 bg-[#061523]/70 p-4 space-y-1 text-sm">
            <p>
              <span className="text-white font-semibold">Email:</span>{' '}
              <a href="mailto:brixellabs@gmail.com" className="text-cyan-400 underline hover:text-cyan-300">
                brixellabs@gmail.com
              </a>
            </p>
            <p><span className="text-white font-semibold">Subject Line:</span> Refund Request – [Project Name]</p>
          </div>
          <p>The request should include:</p>
          <BulletList items={[
            'Full name or business name.',
            'Project reference or name.',
            'Invoice number.',
            'Payment date.',
            'Amount paid.',
            'Reason for the refund request.',
            'Supporting documentation, if applicable.',
          ]} />
          <p>Brixellabs may request additional information to verify the request and assess the project status.</p>
        </>
      )
    },
    {
      id: 'processing-time',
      title: '18. Refund Review and Processing Time',
      content: (
        <>
          <p>Brixellabs aims to acknowledge refund requests within five business days.</p>
          <p>A review will be conducted to determine:</p>
          <BulletList items={[
            'Whether the request is eligible.',
            'What work has been completed.',
            'Whether milestones have been fulfilled.',
            'Whether third-party costs have been incurred.',
            'Whether any outstanding payment obligations exist.',
            'Whether applicable laws require a particular remedy.',
          ]} />
          <p>Where a refund is approved, Brixellabs aims to initiate the refund within 10 business days after approval.</p>
          <p>The actual time for funds to appear in the client&apos;s account may depend on the payment provider, bank, or international payment network.</p>
          <p>Where applicable law requires a shorter processing period, that legal timeframe will take priority.</p>
        </>
      )
    },
    {
      id: 'refund-method',
      title: '19. Refund Method and Transaction Charges',
      content: (
        <>
          <p>Approved refunds will normally be issued through the original payment method where reasonably possible.</p>
          <p>If the original method is unavailable, an alternative mutually agreed payment method may be used.</p>
          <p>Currency conversion differences, bank charges, intermediary fees, and payment provider charges will be handled according to the applicable payment terms and law.</p>
          <p>Brixellabs will not make unauthorized deductions from refunds.</p>
        </>
      )
    },
    {
      id: 'chargebacks',
      title: '20. Chargebacks and Payment Disputes',
      content: (
        <>
          <p>Clients are encouraged to contact Brixellabs before initiating a payment dispute or chargeback.</p>
          <p>We will make reasonable efforts to resolve genuine payment concerns through direct communication.</p>
          <p>Where a chargeback is initiated, Brixellabs may provide relevant documentation to the payment provider, including:</p>
          <BulletList items={[
            'Approved project agreements.',
            'Invoices.',
            'Payment confirmations.',
            'Project progress records.',
            'Communication history.',
            'Evidence of completed deliverables.',
          ]} />
          <p>Nothing in this section restricts any lawful payment dispute or chargeback rights available to clients.</p>
        </>
      )
    },
    {
      id: 'ip-cancellation',
      title: '21. Intellectual Property and Deliverables Following Cancellation',
      content: (
        <>
          <p>If a project is cancelled before final payment and handover:</p>
          <BulletList items={[
            'Brixellabs retains rights to unpaid custom deliverables to the extent permitted by applicable law.',
            'Clients may not commercially use unfinished or unpaid work without written permission.',
            'Completed and paid-for deliverables will be handled according to the project agreement.',
            'Third-party materials remain subject to their respective licences.',
          ]} />
          <p>If a refund is issued in exchange for cancellation or relinquishment of deliverables, the parties may agree in writing on the corresponding intellectual property and usage arrangements.</p>
        </>
      )
    },
    {
      id: 'international-currency',
      title: '22. International Clients and Currency',
      content: (
        <>
          <p>International clients may make payments in USD or another mutually agreed currency.</p>
          <p>Refunds will generally be processed in the original transaction currency where supported by the payment provider.</p>
          <p>Exchange rate fluctuations, conversion differences, and intermediary bank charges may affect the amount received.</p>
          <p>Any applicable deductions must be disclosed and legally permitted.</p>
        </>
      )
    },
    {
      id: 'dispute-resolution',
      title: '23. Dispute Resolution',
      content: (
        <>
          <p>If a disagreement arises regarding a cancellation or refund request, both parties agree to attempt resolution through good-faith communication.</p>
          <p>The parties should first attempt informal resolution within 30 calendar days after written notice of the dispute, unless a shorter period is required by applicable law.</p>
          <p>If the matter cannot be resolved, the parties may pursue mediation or appropriate legal remedies.</p>
        </>
      )
    },
    {
      id: 'governing-law',
      title: '24. Governing Law and Jurisdiction',
      content: (
        <>
          <p>This policy is intended to be governed by the laws of Pakistan, subject to applicable mandatory laws and consumer protections.</p>
          <p>Unless otherwise agreed in a signed project contract, disputes will be submitted to the competent courts in Faisalabad, Punjab, Pakistan, subject to applicable jurisdictional rules.</p>
          <p>Nothing in this policy excludes mandatory legal rights or remedies available to international clients under applicable laws.</p>
        </>
      )
    },
    {
      id: 'policy-updates',
      title: '25. Policy Updates',
      content: (
        <>
          <p>Brixellabs reserves the right to update this Refund &amp; Cancellation Policy when necessary.</p>
          <p>Updated versions will be published on this page with a revised effective or last-updated date.</p>
          <p>Changes will not automatically modify existing signed project agreements unless permitted by those agreements or separately accepted by the parties.</p>
        </>
      )
    },
    {
      id: 'contact',
      title: '26. Contact Information',
      content: (
        <>
          <p>For refund requests, cancellations, or payment-related questions, please contact:</p>
          <div className="rounded-xl border border-slate-800/90 bg-[#061523]/70 p-5 space-y-1.5 text-sm">
            <p className="font-bold text-white text-base">Brixellabs</p>
            <p>
              Website:{' '}
              <a
                href="https://www.brixellabs.com/"
                target="_blank"
                rel="noopener noreferrer"
                className="text-cyan-400 underline hover:text-cyan-300"
              >
                https://www.brixellabs.com/
              </a>
            </p>
            <p>
              Email:{' '}
              <a
                href="mailto:brixellabs@gmail.com"
                className="text-cyan-400 underline hover:text-cyan-300"
              >
                brixellabs@gmail.com
              </a>
            </p>
            <p>Business Location: Faisalabad, Punjab, Pakistan</p>
            <p><span className="text-white font-semibold">Subject Line:</span> Refund / Cancellation Request</p>
          </div>
          <p>We are committed to reviewing refund and cancellation requests fairly, transparently, and in accordance with our contractual obligations and applicable laws.</p>
          <p className="text-white font-medium pt-1">
            Brixellabs values transparent business relationships and aims to handle every cancellation and refund request professionally and fairly.
          </p>
        </>
      )
    }
  ];

  return (
    <div className="relative pt-32 sm:pt-40 pb-24 px-4 sm:px-6 lg:px-8 max-w-4xl mx-auto z-10">

      {/* Header */}
      <div className="text-center mb-12 space-y-4">
        <motion.h1
          initial={{ opacity: 0, y: 15 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.05 }}
          className="text-4xl sm:text-5xl font-extrabold text-white tracking-tight"
        >
          Refund &amp; Cancellation Policy
        </motion.h1>

        <motion.p
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.1 }}
          className="text-sm sm:text-base text-slate-300 max-w-xl mx-auto font-normal leading-relaxed"
        >
          Brixellabs
        </motion.p>

        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.15 }}
          className="inline-block text-left rounded-xl border border-slate-800/90 bg-[#061523]/70 px-5 py-4 text-xs sm:text-sm text-slate-300 space-y-1"
        >
          <p><span className="text-white font-semibold">Effective Date:</span> December 28, 2026</p>
          <p><span className="text-white font-semibold">Last Updated:</span> December 28, 2026</p>
          <p>
            <span className="text-white font-semibold">Website:</span>{' '}
            <a
              href="https://www.brixellabs.com/"
              target="_blank"
              rel="noopener noreferrer"
              className="text-cyan-400 underline hover:text-cyan-300"
            >
              https://www.brixellabs.com/
            </a>
          </p>
          <p>
            <span className="text-white font-semibold">Email:</span>{' '}
            <a
              href="mailto:brixellabs@gmail.com"
              className="text-cyan-400 underline hover:text-cyan-300"
            >
              brixellabs@gmail.com
            </a>
          </p>
          <p><span className="text-white font-semibold">Business Location:</span> Faisalabad, Punjab, Pakistan</p>
        </motion.div>
      </div>

      {/* Detailed Policy Sections */}
      <div className="space-y-10 border-t border-slate-800/80 pt-10">
        {sections.map((section) => (
          <motion.section
            key={section.id}
            id={section.id}
            initial={{ opacity: 0, y: 12 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.05 }}
            transition={{ duration: 0.25 }}
            className="space-y-3"
          >
            <h2 className="text-lg sm:text-xl font-bold text-white tracking-tight">
              {section.title}
            </h2>

            <div className="text-sm text-slate-300 leading-relaxed space-y-3">
              {section.content}
            </div>
          </motion.section>
        ))}
      </div>

      {/* Quick Navigation Footer */}
      <div className="mt-14 pt-8 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <button
            onClick={() => navigate('/privacy-policy')}
            className="text-slate-400 hover:text-cyan-300 transition-colors underline cursor-pointer"
          >
            Privacy Policy
          </button>
          <span className="text-slate-600">·</span>
          <button
            onClick={() => navigate('/terms-of-service')}
            className="text-slate-400 hover:text-cyan-300 transition-colors underline cursor-pointer"
          >
            Terms &amp; Conditions
          </button>
          <span className="text-slate-600">·</span>
          <button
            onClick={() => navigate('/cookie-policy')}
            className="text-slate-400 hover:text-cyan-300 transition-colors underline cursor-pointer"
          >
            Cookie Policy
          </button>
        </div>

        <button
          onClick={() => navigate('/')}
          className="inline-flex items-center gap-2 text-white hover:text-cyan-300 text-sm font-semibold cursor-pointer"
        >
          <FontAwesomeIcon icon={faArrowLeft} className="w-4 h-4 text-white" />
          <span>Return to Homepage</span>
        </button>
      </div>

    </div>
  );
};

export default RefundPolicyPage;
