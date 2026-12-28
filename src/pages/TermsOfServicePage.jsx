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

export const TermsOfServicePage = ({ navigate }) => {
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
    document.title = 'Terms & Conditions | BrixelLabs';
  }, []);

  const sections = [
    {
      id: 'introduction',
      title: '1. Introduction and Acceptance',
      content: (
        <>
          <p>Welcome to Brixellabs (&quot;Company&quot;, &quot;we&quot;, &quot;us&quot;, or &quot;our&quot;).</p>
          <p>Brixellabs is an independent technology and engineering studio providing digital solutions to individuals, startups, businesses, and organizations worldwide.</p>
          <p>Our services include:</p>
          <BulletList items={[
            'Website Design and Development',
            'Web and Mobile Application Development',
            'UI/UX and Graphic Design',
            'Artificial Intelligence and Machine Learning',
            'AI Agents, Chatbots, and Business Automation',
            'Custom Software and SaaS Development',
            'API Development and Third-Party Integrations',
            'Shopify and E-commerce Development',
            'Data Scraping and Data Processing',
            'Dashboards and Business Intelligence',
            'Social Media Management',
            'Technical Consulting and Software Maintenance',
          ]} />
          <p>By accessing our website, requesting a quotation, approving a proposal, or engaging our services, you agree to these Terms &amp; Conditions.</p>
          <p>If you do not agree with these terms, you should not use our services.</p>
        </>
      )
    },
    {
      id: 'international-clients',
      title: '2. International Clients',
      content: (
        <>
          <p>Brixellabs provides services to clients in Pakistan and internationally.</p>
          <p>These terms apply to all clients regardless of their geographical location, subject to applicable local laws and mandatory consumer protections.</p>
          <p>International clients are responsible for:</p>
          <BulletList items={[
            'Providing accurate contact and billing information.',
            'Complying with applicable laws in their jurisdiction.',
            'Paying applicable transaction, currency conversion, and intermediary bank charges.',
            'Obtaining necessary permissions and licences for materials they provide.',
            'Understanding applicable tax and regulatory obligations.',
          ]} />
          <p>Project prices, payment schedules, currencies, and applicable taxes will be specified in the relevant proposal or invoice.</p>
        </>
      )
    },
    {
      id: 'pricing-policy',
      title: '3. Project Minimum Budget and Pricing Policy',
      content: (
        <>
          <p>Brixellabs operates on a custom project-based pricing model.</p>
          <p>Every project is evaluated according to its complexity, technical requirements, features, integrations, resources, estimated development hours, and delivery expectations.</p>

          <SubHeading>3.1 Minimum Project Budget</SubHeading>
          <p>The minimum project engagement for international clients starts at USD $500.</p>
          <p>Projects with a budget below USD $500 may be declined at Brixellabs&apos; discretion.</p>
          <p>This minimum engagement fee does not guarantee that every requested feature or service can be delivered within this budget.</p>

          <SubHeading>3.2 Indicative Starting Prices</SubHeading>
          <p>The following prices represent indicative starting budgets and are not fixed quotations.</p>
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
          <p>Actual project pricing depends on technical complexity, features, integrations, design requirements, development time, and approved project scope.</p>

          <SubHeading>3.3 Custom Quotations</SubHeading>
          <p>Every project receives an individual quotation based on the client&apos;s requirements.</p>
          <p>A quotation may include:</p>
          <BulletList items={[
            'Project scope and objectives.',
            'Technical specifications.',
            'Agreed deliverables.',
            'Development phases.',
            'Estimated timeline.',
            'Project cost.',
            'Payment milestones.',
            'Included revisions.',
            'Additional service charges.',
          ]} />
          <p>Brixellabs reserves the right to provide a higher quotation where specialized development, additional resources, or advanced technical implementation is required.</p>

          <SubHeading>3.4 Quotation Validity</SubHeading>
          <p>Unless otherwise specified, quotations remain valid for 15 calendar days from the date of issue.</p>
          <p>After this period, pricing, availability, and estimated delivery schedules may be revised.</p>

          <SubHeading>3.5 Pricing Currency</SubHeading>
          <p>International project quotations will generally be provided in USD unless another currency is mutually agreed upon in writing.</p>

          <SubHeading>3.6 Additional Costs</SubHeading>
          <p>The following expenses are not automatically included in project prices:</p>
          <BulletList items={[
            'Domain registration.',
            'Website hosting and cloud infrastructure.',
            'Premium plugins, themes, and software licences.',
            'Paid APIs and third-party subscriptions.',
            'Stock images, fonts, and licensed assets.',
            'Payment gateway charges.',
            'Additional development hours.',
            'External service provider fees.',
            'Ongoing maintenance and support.',
          ]} />
          <p>Any additional expense will be communicated to the client before it is incurred, where reasonably practicable.</p>

          <SubHeading>3.7 Pricing Updates</SubHeading>
          <p>Brixellabs reserves the right to revise its minimum project budget and indicative starting prices for future engagements.</p>
          <p>Updated prices will not automatically change an already approved quotation or signed project agreement.</p>
        </>
      )
    },
    {
      id: 'project-agreement',
      title: '4. Project Agreement and Scope of Work',
      content: (
        <>
          <p>Every confirmed project must have an approved written proposal, quotation, or Statement of Work (SOW).</p>
          <p>The project agreement may specify:</p>
          <BulletList items={[
            'Project description and objectives.',
            'Technical requirements.',
            'Agreed features and functionality.',
            'Number of pages, screens, or modules.',
            'Design requirements.',
            'Development requirements.',
            'Third-party integrations.',
            'Deliverables and exclusions.',
            'Development milestones.',
            'Estimated delivery timeline.',
            'Project pricing.',
            'Payment schedule.',
            'Included revisions.',
            'Maintenance and support arrangements.',
          ]} />
          <p>Only services and features expressly mentioned in the approved agreement are included in the project price.</p>
          <p>Any feature or functionality not mentioned in the agreement will be considered additional work.</p>
          <p>If these website terms conflict with a signed project-specific agreement, the project-specific agreement will prevail to the extent of the conflict.</p>
        </>
      )
    },
    {
      id: 'deliverables',
      title: '5. Project Deliverables',
      content: (
        <>
          <p>Brixellabs will deliver the items expressly agreed upon in the approved project proposal.</p>
          <p>Depending on the project, deliverables may include:</p>
          <BulletList items={[
            'Completed website or web application.',
            'Mobile application builds.',
            'UI/UX designs and approved design files.',
            'Agreed source code.',
            'Configured backend and database components.',
            'Agreed API integrations.',
            'AI models, agents, or automation workflows.',
            'Technical documentation.',
            'Deployment and configuration.',
            'Agreed testing and quality assurance.',
            'Final project handover materials.',
          ]} />

          <SubHeading>5.1 Deliverable Exclusions</SubHeading>
          <p>Unless expressly included in the project agreement, the following are not automatically included:</p>
          <BulletList items={[
            'Unlimited revisions.',
            'Unlimited development changes.',
            'Ongoing maintenance.',
            'Lifetime technical support.',
            'Domain and hosting expenses.',
            'Third-party subscription fees.',
            'Paid API credits.',
            'Search engine ranking guarantees.',
            'Marketing and advertising campaigns.',
            'Content writing and copywriting.',
            'Data entry and manual data collection.',
            'Additional features requested after approval.',
            'Future upgrades and new versions.',
            'Transfer of third-party software licences.',
            'Additional training sessions.',
          ]} />

          <SubHeading>5.2 Final Delivery</SubHeading>
          <p>Final delivery will normally take place after:</p>
          <BulletList items={[
            'Agreed development work is completed.',
            'The client has received an opportunity to review deliverables.',
            'Outstanding payments have been settled.',
            'Required handover conditions have been fulfilled.',
          ]} />
          <p>The delivery format will depend on the approved project agreement.</p>
        </>
      )
    },
    {
      id: 'development-policy',
      title: '6. Project Development and Under-Progress Policy',
      content: (
        <>
          <p>Once a project is approved and the initial payment is received, Brixellabs may begin project execution.</p>
          <p>Projects may pass through the following stages:</p>
          <BulletList items={[
            'Requirement Analysis.',
            'Planning and Architecture.',
            'UI/UX Design.',
            'Development and Implementation.',
            'Testing and Quality Assurance.',
            'Client Review.',
            'Revisions and Final Adjustments.',
            'Deployment and Handover.',
          ]} />

          <SubHeading>6.1 Under-Progress Projects</SubHeading>
          <p>A project marked as &quot;In Progress&quot;, &quot;Under Development&quot;, or &quot;Under Progress&quot; means that development activities are ongoing or the project is proceeding through its agreed milestones.</p>
          <p>During this period:</p>
          <BulletList items={[
            'Features may be incomplete.',
            'Designs may be awaiting approval.',
            'Certain functionalities may not yet be available.',
            'Testing may still be underway.',
            'Temporary bugs or technical issues may occur.',
            'The project may not be ready for production use.',
          ]} />
          <p>An unfinished development environment must not be considered the final approved product.</p>

          <SubHeading>6.2 Progress Updates</SubHeading>
          <p>Brixellabs will provide updates according to the communication schedule agreed upon with the client.</p>
          <p>Updates may include:</p>
          <BulletList items={[
            'Completed milestones.',
            'Current development status.',
            'Pending tasks.',
            'Technical challenges.',
            'Upcoming milestones.',
            'Client feedback requirements.',
          ]} />
          <p>Progress updates do not constitute final project acceptance.</p>

          <SubHeading>6.3 Demonstrations and Preview Access</SubHeading>
          <p>Where applicable, clients may receive access to development previews, staging environments, prototypes, or demonstration builds.</p>
          <p>Such access is provided for review purposes only.</p>
          <p>Clients must not commercially exploit, distribute, or publicly launch unfinished work without written permission.</p>

          <SubHeading>6.4 Development Delays</SubHeading>
          <p>Project timelines are estimates based on the approved scope and timely client cooperation.</p>
          <p>Delays may occur due to:</p>
          <BulletList items={[
            'Changes in project requirements.',
            'Delayed client feedback.',
            'Missing content or documentation.',
            'Third-party API issues.',
            'Hosting or infrastructure problems.',
            'Technical dependencies.',
            'Unexpected compatibility or security issues.',
            'Events beyond reasonable control.',
          ]} />
          <p>Brixellabs will communicate material delays and provide a revised timeline where reasonably possible.</p>
        </>
      )
    },
    {
      id: 'payment-terms',
      title: '7. Payment Terms and Milestones',
      content: (
        <>
          <p>All payment arrangements will be confirmed before project commencement.</p>
          <p>Unless otherwise agreed in writing, our standard payment structure is:</p>
          <DataTable
            headers={['Payment Stage', 'Amount']}
            rows={[
              ['Initial advance payment', '50%'],
              ['Development milestone payment', '30%'],
              ['Final payment before handover', '20%'],
            ]}
          />
          <p>The payment structure may be adjusted according to project size, complexity, and duration.</p>

          <SubHeading>7.1 Initial Payment</SubHeading>
          <p>The project will normally begin after the initial payment has been received and the project requirements have been approved.</p>

          <SubHeading>7.2 Milestone Payments</SubHeading>
          <p>Milestone invoices must be paid according to the agreed payment schedule.</p>
          <p>Brixellabs may pause development if an agreed payment becomes overdue.</p>

          <SubHeading>7.3 Final Payment</SubHeading>
          <p>All outstanding payments must be settled before final source-code transfer, production deployment under client ownership, or transfer of agreed intellectual property rights.</p>

          <SubHeading>7.4 Payment Methods</SubHeading>
          <p>Accepted payment methods will be communicated during quotation and invoicing.</p>
          <p>Depending on availability, these may include international bank transfers, approved online payment services, or other mutually agreed payment channels.</p>

          <SubHeading>7.5 Currency and Conversion</SubHeading>
          <p>Where payment is made in a different currency, the client is responsible for applicable currency conversion and transaction charges unless otherwise agreed.</p>

          <SubHeading>7.6 Late Payments</SubHeading>
          <p>Invoices must be paid by their stated due dates.</p>
          <p>If payment becomes overdue, Brixellabs may:</p>
          <BulletList items={[
            'Send payment reminders.',
            'Suspend development activities.',
            'Withhold unpaid deliverables.',
            'Restrict access to unpaid services.',
            'Revise the delivery schedule.',
            'Terminate the engagement after appropriate written notice.',
          ]} />
          <p>Late-payment interest or collection charges will apply only where expressly agreed and legally permitted.</p>
        </>
      )
    },
    {
      id: 'project-acceptance',
      title: '8. Project Acceptance and Eligibility',
      content: (
        <>
          <p>Brixellabs reserves the right to decline projects that:</p>
          <BulletList items={[
            'Fall below the minimum project budget.',
            'Require unrealistic delivery timelines.',
            'Contain unclear or constantly changing requirements.',
            'Exceed available technical capacity.',
            'Involve unlawful or unethical activities.',
            'Require services outside our capabilities.',
          ]} />
          <p>Submitting an enquiry does not guarantee project acceptance.</p>
        </>
      )
    },
    {
      id: 'client-responsibilities',
      title: '9. Client Responsibilities',
      content: (
        <>
          <p>Clients are responsible for cooperating throughout the project.</p>
          <p>The client agrees to:</p>
          <BulletList items={[
            'Provide accurate project requirements.',
            'Supply necessary text, images, logos, and other materials.',
            'Provide required credentials and account access securely.',
            'Provide necessary permissions for supplied materials.',
            'Respond to questions and approval requests promptly.',
            'Review designs and development previews.',
            'Provide clear and consolidated feedback.',
            'Make milestone payments on time.',
            'Cooperate with testing and deployment.',
            'Appoint an authorized representative where necessary.',
          ]} />
          <p>Brixellabs is not responsible for delays caused by incomplete information, unavailable resources, or delayed client decisions.</p>
        </>
      )
    },
    {
      id: 'client-feedback',
      title: '10. Client Feedback and Approval',
      content: (
        <>
          <p>Clients are responsible for reviewing work at agreed milestones.</p>
          <p>Unless the project agreement specifies otherwise, clients should provide feedback within five business days of receiving a review submission.</p>
          <p>Feedback should be clear, specific, and related to the approved scope.</p>
          <p>Changes to previously approved requirements may be treated as additional work.</p>
          <p>Silence or failure to respond will not automatically constitute final acceptance of a deliverable.</p>
        </>
      )
    },
    {
      id: 'project-pause',
      title: '11. Project Pause, Client Inactivity and Abandoned Projects',
      content: (
        <>
          <SubHeading>11.1 Temporary Project Pause</SubHeading>
          <p>Brixellabs may temporarily pause a project if:</p>
          <BulletList items={[
            'Required materials are not provided.',
            'Feedback or approvals remain outstanding.',
            'Payments become overdue.',
            'Required account access is unavailable.',
            'The client requests suspension.',
            'Technical or operational circumstances prevent continuation.',
          ]} />

          <SubHeading>11.2 Extended Inactivity</SubHeading>
          <p>If a client does not respond to important project communications for 15 consecutive calendar days, Brixellabs may issue a written inactivity notice.</p>
          <p>If no response is received within a further 15 calendar days, Brixellabs may classify the project as inactive and suspend development.</p>

          <SubHeading>11.3 Project Resumption</SubHeading>
          <p>Resuming a paused project may require:</p>
          <BulletList items={[
            'Availability confirmation.',
            'A revised development schedule.',
            'Updated requirements.',
            'Reassessment of technical dependencies.',
            'Settlement of outstanding invoices.',
            'A reasonable resumption fee, if disclosed and agreed before work resumes.',
          ]} />
          <p>Previously completed work and payments will be accounted for according to the project agreement.</p>

          <SubHeading>11.4 Long-Term Abandonment</SubHeading>
          <p>If a client remains unresponsive for 60 consecutive calendar days despite reasonable written attempts to contact them, Brixellabs may initiate project termination under Section 22.</p>
          <p>Payment obligations for completed work, committed expenses, and agreed cancellation charges will be determined under the project agreement and applicable law.</p>
        </>
      )
    },
    {
      id: 'revisions',
      title: '12. Revisions and Change Requests',
      content: (
        <>
          <p>Each project will specify the number of included revision rounds.</p>
          <p>Unless otherwise agreed, a standard design or development project includes up to two reasonable revision rounds per approved design or milestone.</p>

          <SubHeading>12.1 Included Revisions</SubHeading>
          <p>Included revisions may cover:</p>
          <BulletList items={[
            'Minor visual adjustments.',
            'Text corrections.',
            'Spacing and layout refinements.',
            'Minor styling adjustments.',
            'Small changes that do not alter approved functionality.',
          ]} />

          <SubHeading>12.2 Additional Revisions</SubHeading>
          <p>Additional charges may apply to:</p>
          <BulletList items={[
            'New features.',
            'New pages or application screens.',
            'Major design changes after approval.',
            'Changes in technology or architecture.',
            'Changes to project objectives.',
            'Additional integrations.',
            'Complete redesign requests.',
            'Substantial redevelopment.',
          ]} />
          <p>Out-of-scope changes will be estimated and approved before implementation.</p>
        </>
      )
    },
    {
      id: 'qa-testing',
      title: '13. Quality Assurance and Testing',
      content: (
        <>
          <p>Brixellabs will perform reasonable testing according to the nature and scope of the project.</p>
          <p>Testing may include:</p>
          <BulletList items={[
            'Functional testing.',
            'Responsive layout testing.',
            'Compatibility checks.',
            'Basic performance testing.',
            'Integration testing.',
            'Agreed user acceptance testing.',
            'Basic security checks.',
          ]} />
          <p>Testing coverage and supported devices, browsers, platforms, and environments will depend on the project agreement.</p>
          <p>Brixellabs does not guarantee that software will be completely free from defects or compatible with every device, browser, operating system, or third-party service.</p>
        </>
      )
    },
    {
      id: 'acceptance-defects',
      title: '14. Client Acceptance and Defect Reporting',
      content: (
        <>
          <p>After a milestone or final delivery is submitted, the client should review it against the approved specifications.</p>
          <p>Unless otherwise agreed, the client will have seven calendar days to report material defects in writing.</p>
          <p>Brixellabs will review valid reports and make reasonable efforts to correct reproducible issues that fall within the agreed scope.</p>
          <p>Requests for new functionality or changes to approved requirements are not defects and may incur additional charges.</p>
        </>
      )
    },
    {
      id: 'intellectual-property',
      title: '15. Intellectual Property Rights and Ownership',
      content: (
        <>
          <SubHeading>15.1 Client Ownership</SubHeading>
          <p>Upon receipt of full payment, the client will receive ownership or the agreed licence to custom deliverables specifically developed for them, as defined in the project agreement.</p>
          <p>Where the agreement provides for assignment, the assignment will take effect after full payment.</p>

          <SubHeading>15.2 Brixellabs Retained Rights</SubHeading>
          <p>Brixellabs retains ownership of:</p>
          <BulletList items={[
            'Pre-existing source code.',
            'Internal development tools.',
            'Frameworks and libraries.',
            'Reusable components.',
            'Development methodologies.',
            'Templates and internal systems.',
            'Proprietary processes.',
            'General technical knowledge.',
            'Background intellectual property.',
          ]} />
          <p>The client receives no ownership of these materials unless expressly agreed in writing.</p>

          <SubHeading>15.3 Third-Party Materials</SubHeading>
          <p>Third-party software, open-source libraries, fonts, stock assets, plugins, and APIs remain subject to their respective licence agreements.</p>
          <p>Brixellabs cannot transfer ownership of materials belonging to third parties.</p>

          <SubHeading>15.4 Unpaid Projects</SubHeading>
          <p>Until all agreed payments are received, Brixellabs retains ownership of unpaid custom deliverables to the extent permitted by applicable law.</p>
          <p>Clients may not commercially use, distribute, or claim ownership of unpaid work without written permission.</p>
        </>
      )
    },
    {
      id: 'portfolio-rights',
      title: '16. Portfolio and Promotional Rights',
      content: (
        <>
          <p>Unless otherwise agreed in writing, Brixellabs may identify the client and display publicly released project work in its:</p>
          <BulletList items={[
            'Website portfolio.',
            'Case studies.',
            'Social media.',
            'Marketing materials.',
            'Business presentations.',
          ]} />
          <p>Brixellabs will not intentionally publish confidential information, private credentials, or unpublished business data.</p>
          <p>Clients requiring strict confidentiality or a non-disclosure arrangement must notify Brixellabs before project commencement.</p>
        </>
      )
    },
    {
      id: 'confidentiality',
      title: '17. Confidentiality',
      content: (
        <>
          <p>Both parties agree to handle confidential information responsibly.</p>
          <p>Confidential information may include business strategies, source code, technical documentation, customer information, financial information, credentials, unpublished product concepts, and proprietary business information.</p>
          <p>Neither party should disclose confidential information to unauthorized third parties.</p>
          <p>This obligation does not apply to information that:</p>
          <BulletList items={[
            'Is publicly available through no breach of this agreement.',
            'Was lawfully known before disclosure.',
            'Is independently developed without using confidential information.',
            'Must be disclosed under applicable law or a valid legal order.',
          ]} />
          <p>Where appropriate, the parties may sign a separate Non-Disclosure Agreement (NDA).</p>
        </>
      )
    },
    {
      id: 'third-party-services',
      title: '18. Third-Party Services and Dependencies',
      content: (
        <>
          <p>Some projects depend on external platforms and services, including:</p>
          <BulletList items={[
            'Cloud hosting providers.',
            'Payment gateways.',
            'APIs.',
            'Shopify.',
            'WordPress.',
            'Google services.',
            'AI model providers.',
            'External software platforms.',
            'Domain registrars.',
            'Database providers.',
          ]} />
          <p>These services are governed by their own terms, policies, availability, and pricing.</p>
          <p>Brixellabs is not responsible for independent third-party outages, pricing changes, account suspensions, API discontinuations, or policy changes.</p>
          <p>Additional costs arising from third-party services will be communicated where applicable.</p>
        </>
      )
    },
    {
      id: 'ai-solutions',
      title: '19. Artificial Intelligence and Automated Solutions',
      content: (
        <>
          <p>Brixellabs may develop or integrate artificial intelligence, machine learning models, AI agents, chatbots, and automated workflows.</p>
          <p>Clients acknowledge that:</p>
          <BulletList items={[
            'AI-generated outputs may occasionally be inaccurate.',
            'Machine learning systems depend on data quality.',
            'AI performance may vary across different inputs and environments.',
            'Third-party AI providers may change their models or policies.',
            'AI systems should be tested before being used for critical decisions.',
            'Human review may be necessary for sensitive or high-impact applications.',
          ]} />
          <p>Unless expressly agreed, Brixellabs does not guarantee specific AI accuracy, business outcomes, revenue increases, or uninterrupted model availability.</p>
          <p>Clients are responsible for ensuring their use of AI solutions complies with applicable laws and regulations.</p>
        </>
      )
    },
    {
      id: 'data-scraping',
      title: '20. Data Scraping and Lawful Use',
      content: (
        <>
          <p>Where Brixellabs provides data extraction, scraping, or market intelligence solutions, clients must ensure that their intended use is lawful.</p>
          <p>Clients must not use our services to:</p>
          <BulletList items={[
            'Access systems without authorization.',
            'Collect personal information unlawfully.',
            'Circumvent access controls.',
            'Violate applicable privacy laws.',
            'Infringe intellectual property rights.',
            'Engage in harassment, fraud, or unlawful surveillance.',
            'Violate third-party contractual restrictions.',
          ]} />
          <p>Clients are responsible for obtaining necessary permissions, licences, and legal authorizations for requested data collection.</p>
          <p>Brixellabs reserves the right to reject or discontinue unlawful requests.</p>
        </>
      )
    },
    {
      id: 'warranties-maintenance',
      title: '21. Warranties and Maintenance',
      content: (
        <>
          <p>Unless otherwise stated in a project agreement, Brixellabs provides a 30-calendar-day post-delivery defect correction period for reproducible defects directly attributable to delivered custom work and falling within the approved scope.</p>
          <p>This period:</p>
          <BulletList items={[
            'Does not cover new features.',
            'Does not cover changes requested after acceptance.',
            'Does not cover unauthorized modifications.',
            'Does not cover third-party outages.',
            'Does not cover external hosting or infrastructure failures.',
            'Does not cover misuse or improper client configuration.',
          ]} />
          <p>Ongoing maintenance, security updates, upgrades, backups, monitoring, and technical support require a separate agreement unless included in the original scope.</p>
        </>
      )
    },
    {
      id: 'cancellation-termination',
      title: '22. Cancellation and Termination',
      content: (
        <>
          <p>Either party may request project termination in accordance with the project agreement.</p>
          <p>Brixellabs may suspend or terminate an engagement if:</p>
          <BulletList items={[
            'The client repeatedly fails to make required payments.',
            'The client engages in unlawful activities.',
            'The client materially breaches the agreement.',
            'The client fails to cooperate after reasonable written notices.',
            'The project becomes technically or legally impractical.',
            'Confidential information or intellectual property is misused.',
          ]} />
          <p>Where appropriate, the affected party will receive written notice and a reasonable opportunity to remedy the breach.</p>

          <SubHeading>22.1 Client-Initiated Cancellation</SubHeading>
          <p>If a client cancels after development has started, the client remains responsible for:</p>
          <BulletList items={[
            'Completed work.',
            'Approved milestones.',
            'Work performed up to the effective termination date.',
            'Non-cancellable third-party expenses.',
            'Other agreed and legally recoverable cancellation costs.',
          ]} />
          <p>Any refund or outstanding balance will be calculated according to the work completed, project agreement, and applicable law.</p>

          <SubHeading>22.2 Brixellabs-Initiated Termination</SubHeading>
          <p>If Brixellabs terminates a project without client breach or another contractual justification, payments for unperformed services will be handled according to the project agreement and applicable law.</p>

          <SubHeading>22.3 Handover After Termination</SubHeading>
          <p>Upon settlement of outstanding amounts, the parties will agree on transfer of completed and paid-for deliverables, subject to third-party licensing and ownership restrictions.</p>
        </>
      )
    },
    {
      id: 'refund-policy',
      title: '23. Refund Policy',
      content: (
        <>
          <p>Because our services involve customized professional work, refunds are not automatically available once work has been performed.</p>
          <p>The following principles apply:</p>
          <BulletList items={[
            'Payments for completed and accepted milestones are generally non-refundable, subject to applicable law.',
            'Payments covering work not yet performed may be refundable where required by the agreement or applicable law.',
            'Approved third-party expenses and non-refundable licence costs may be deducted where legally permitted.',
            'Refund requests will be reviewed individually.',
            'Approved refunds will be processed through an agreed payment channel.',
          ]} />
          <p>Nothing in this policy excludes mandatory refund or consumer rights that cannot legally be waived.</p>
        </>
      )
    },
    {
      id: 'liability',
      title: '24. Limitation of Liability',
      content: (
        <>
          <p>To the maximum extent permitted by applicable law, Brixellabs will not be liable for indirect or consequential losses, loss of anticipated profits, business opportunities, goodwill, third-party service interruptions, external API unavailability, or data loss caused by failures outside our control.</p>
          <p>Subject to mandatory legal exceptions, Brixellabs&apos; aggregate liability arising from a particular project will not exceed the total fees actually paid or payable to Brixellabs for that project during the six months preceding the event giving rise to the claim.</p>
          <p>Nothing in these terms limits liability where such limitation is prohibited by applicable law, including liability for fraud, wilful misconduct, or other non-excludable obligations.</p>
        </>
      )
    },
    {
      id: 'indemnification',
      title: '25. Indemnification',
      content: (
        <>
          <p>The client is responsible for claims arising from:</p>
          <BulletList items={[
            'Materials supplied by the client.',
            'Unauthorized use of third-party content.',
            'Unlawful instructions or activities.',
            'Client violations of applicable laws.',
            'Misuse of delivered software.',
            'Breaches of third-party rights by client-provided materials.',
          ]} />
          <p>Any indemnification obligation applies only to the extent permitted by applicable law and to losses attributable to the relevant party&apos;s acts or omissions.</p>
        </>
      )
    },
    {
      id: 'privacy-data',
      title: '26. Privacy and Data Protection',
      content: (
        <>
          <p>Brixellabs respects the privacy of website visitors and clients.</p>
          <p>
            Personal information collected through our website, communication channels, or project engagements is handled according to our separate{' '}
            <button
              type="button"
              onClick={() => navigate('/privacy-policy')}
              className="text-cyan-400 underline hover:text-cyan-300 cursor-pointer"
            >
              Privacy Policy
            </button>.
          </p>
          <p>Where a project involves processing personal data on behalf of a client, the parties may require a separate Data Processing Agreement (DPA).</p>
        </>
      )
    },
    {
      id: 'international-transfers',
      title: '27. International Data Transfers',
      content: (
        <>
          <p>International projects may involve cloud services, communication tools, development platforms, and service providers located in different countries.</p>
          <p>Where personal data is transferred internationally, Brixellabs will take the steps required by applicable data protection laws, which may include appropriate contractual safeguards.</p>
        </>
      )
    },
    {
      id: 'force-majeure',
      title: '28. Force Majeure',
      content: (
        <>
          <p>Neither party will be responsible for failure or delay caused by circumstances reasonably beyond its control, including:</p>
          <BulletList items={[
            'Natural disasters.',
            'War or civil unrest.',
            'Government restrictions.',
            'Internet infrastructure failures.',
            'Major cyber incidents.',
            'Widespread power outages.',
            'Pandemics.',
            'Third-party infrastructure failures.',
            'Other unforeseeable events.',
          ]} />
          <p>The affected party will notify the other party as soon as reasonably practicable and make reasonable efforts to minimize the impact.</p>
        </>
      )
    },
    {
      id: 'dispute-resolution',
      title: '29. Dispute Resolution',
      content: (
        <>
          <p>If a disagreement arises, both parties agree to attempt resolution through good-faith communication.</p>
          <p>The parties should first attempt an informal resolution within 30 calendar days after written notice of the dispute.</p>
          <p>If the dispute cannot be resolved, the parties may pursue mediation or other appropriate legal remedies.</p>
          <p>Nothing prevents either party from seeking urgent legal relief where necessary.</p>
        </>
      )
    },
    {
      id: 'governing-law',
      title: '30. Governing Law and Jurisdiction',
      content: (
        <>
          <p>These website terms are intended to be governed by the laws of Pakistan, subject to applicable mandatory laws and consumer protections.</p>
          <p>Unless otherwise agreed in a signed project contract, disputes will be submitted to the competent courts in Faisalabad, Punjab, Pakistan, subject to applicable jurisdictional rules.</p>
          <p>Mandatory laws in a client&apos;s jurisdiction may also apply.</p>
        </>
      )
    },
    {
      id: 'amendments',
      title: '31. Amendments and Updates',
      content: (
        <>
          <p>Brixellabs reserves the right to update these Terms &amp; Conditions when necessary.</p>
          <p>Updated terms will be published on this page with a revised effective or last-updated date.</p>
          <p>Changes will not automatically modify an existing signed project agreement unless permitted by that agreement or separately accepted by the parties.</p>
        </>
      )
    },
    {
      id: 'severability',
      title: '32. Severability',
      content: (
        <p>If any provision is found invalid or unenforceable, the remaining provisions will continue to apply to the extent permitted by law.</p>
      )
    },
    {
      id: 'entire-agreement',
      title: '33. Entire Agreement',
      content: (
        <p>These terms, together with any approved project proposal, Statement of Work, invoice, NDA, and other applicable written agreements, constitute the agreement between Brixellabs and the client regarding the relevant services.</p>
      )
    },
    {
      id: 'contact',
      title: '34. Contact Information',
      content: (
        <>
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
          </div>
          <p>For questions regarding these Terms &amp; Conditions, project agreements, or service policies, please contact us.</p>
          <p className="text-white font-medium pt-1">
            By engaging Brixellabs&apos; services, you acknowledge that you have read and understood these Terms &amp; Conditions.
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
          Terms &amp; Conditions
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

      {/* Detailed Sections */}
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

      {/* Legal Footer Navigation */}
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
            onClick={() => navigate('/refund-policy')}
            className="text-slate-400 hover:text-cyan-300 transition-colors underline cursor-pointer"
          >
            Refund Policy
          </button>
          <span className="text-slate-600">·</span>
          <button
            onClick={() => navigate('/cookie-policy')}
            className="text-slate-400 hover:text-cyan-300 transition-colors underline cursor-pointer"
          >
            Cookie Policy
          </button>
          <span className="text-slate-600">·</span>
          <button
            onClick={() => navigate('/data-deletion')}
            className="text-slate-400 hover:text-cyan-300 transition-colors underline cursor-pointer"
          >
            Data Deletion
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

export default TermsOfServicePage;
