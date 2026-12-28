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

export const PrivacyPolicyPage = ({ navigate }) => {
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
    document.title = 'Privacy Policy | BrixelLabs';
  }, []);

  const sections = [
    {
      id: 'introduction',
      title: '1. Introduction',
      content: (
        <>
          <p>Brixellabs (&quot;Company&quot;, &quot;we&quot;, &quot;us&quot;, or &quot;our&quot;) respects your privacy and is committed to protecting personal information collected through our website, services, and business communications.</p>
          <p>This Privacy Policy explains:</p>
          <BulletList items={[
            'What personal information we collect.',
            'How we collect information.',
            'Why we use personal information.',
            'How we store and protect information.',
            'When information may be shared.',
            'How international data transfers are handled.',
            'What privacy rights may be available to you.',
            'How you can contact us regarding privacy concerns.',
          ]} />
          <p>This policy applies to website visitors, prospective clients, existing clients, business partners, and individuals communicating with Brixellabs.</p>
        </>
      )
    },
    {
      id: 'information-collected',
      title: '2. Information We Collect',
      content: (
        <>
          <p>Depending on how you interact with us, we may collect the following categories of information.</p>

          <SubHeading>2.1 Personal Identification Information</SubHeading>
          <p>This may include:</p>
          <BulletList items={[
            'Full name.',
            'Business or company name.',
            'Email address.',
            'Telephone number.',
            'Country and general location.',
            'Job title or professional role.',
          ]} />

          <SubHeading>2.2 Project and Business Information</SubHeading>
          <p>When you request our services, we may collect:</p>
          <BulletList items={[
            'Project descriptions.',
            'Business requirements.',
            'Technical specifications.',
            'Project documents.',
            'Brand assets.',
            'Design references.',
            'Files and materials supplied by you.',
            'Project communication records.',
            'Development-related information.',
          ]} />

          <SubHeading>2.3 Payment and Billing Information</SubHeading>
          <p>We may collect information necessary for billing and payment administration, including:</p>
          <BulletList items={[
            'Billing name.',
            'Billing address.',
            'Country.',
            'Invoice details.',
            'Transaction references.',
            'Payment status.',
            'Relevant tax information.',
          ]} />
          <p>Payment processing may be handled by independent payment providers under their own privacy policies.</p>
          <p>We do not intend to collect or store full payment card details directly unless a specific secure payment arrangement requires it.</p>

          <SubHeading>2.4 Technical and Usage Information</SubHeading>
          <p>Depending on website configuration and technologies used, certain technical information may be collected automatically.</p>
          <p>This may include:</p>
          <BulletList items={[
            'IP address.',
            'Browser type.',
            'Device information.',
            'Operating system.',
            'Referring website.',
            'Pages visited.',
            'Visit timestamps.',
            'General website interaction data.',
            'Diagnostic and error information.',
          ]} />

          <SubHeading>2.5 Communication Information</SubHeading>
          <p>We may retain communications exchanged through:</p>
          <BulletList items={[
            'Email.',
            'Website contact forms.',
            'Business messaging platforms.',
            'Project management platforms.',
            'Online meetings.',
            'Other authorized communication channels.',
          ]} />
          <p>These records help us manage enquiries, project requirements, support requests, and business relationships.</p>
        </>
      )
    },
    {
      id: 'how-we-collect',
      title: '3. How We Collect Information',
      content: (
        <>
          <p>We collect information through several methods.</p>

          <SubHeading>3.1 Directly From You</SubHeading>
          <p>You may provide information when you:</p>
          <BulletList items={[
            'Submit a contact form.',
            'Request a quotation.',
            'Schedule a consultation.',
            'Purchase or engage our services.',
            'Sign a project agreement.',
            'Send us an email.',
            'Share project files.',
            'Communicate with our team.',
          ]} />

          <SubHeading>3.2 Automatically Through Our Website</SubHeading>
          <p>Certain technical information may be collected through server logs, cookies, analytics technologies, and similar tools, depending on which technologies are enabled.</p>

          <SubHeading>3.3 From Third-Party Services</SubHeading>
          <p>Where necessary, we may receive relevant information through payment providers, scheduling platforms, hosting providers, or other services used to facilitate our business operations.</p>
          <p>We do not intentionally purchase personal information databases for unsolicited marketing.</p>
        </>
      )
    },
    {
      id: 'how-we-use',
      title: '4. How We Use Your Information',
      content: (
        <>
          <p>Brixellabs may use collected information for the following purposes.</p>

          <SubHeading>4.1 Business Communication</SubHeading>
          <BulletList items={[
            'Responding to enquiries.',
            'Providing quotations.',
            'Scheduling consultations.',
            'Communicating project updates.',
            'Sending invoices and payment reminders.',
            'Providing customer support.',
          ]} />

          <SubHeading>4.2 Project Execution</SubHeading>
          <BulletList items={[
            'Understanding project requirements.',
            'Planning development activities.',
            'Creating and delivering agreed solutions.',
            'Managing project documentation.',
            'Coordinating testing and deployment.',
            'Maintaining project records.',
          ]} />

          <SubHeading>4.3 Business Administration</SubHeading>
          <BulletList items={[
            'Processing payments.',
            'Maintaining financial records.',
            'Managing contracts.',
            'Preventing fraudulent activities.',
            'Handling disputes.',
            'Meeting legal and regulatory obligations.',
          ]} />

          <SubHeading>4.4 Website Improvement</SubHeading>
          <BulletList items={[
            'Monitoring website performance.',
            'Identifying technical errors.',
            'Improving user experience.',
            'Understanding general visitor behaviour.',
            'Maintaining website security.',
          ]} />

          <SubHeading>4.5 Marketing and Business Updates</SubHeading>
          <p>Where permitted by applicable law, we may use contact information to share:</p>
          <BulletList items={[
            'Company updates.',
            'New services.',
            'Business announcements.',
            'Relevant technical information.',
            'Promotional communications.',
          ]} />
          <p>You may opt out of marketing communications at any time.</p>
          <p>We will not use your information for unrelated marketing purposes without an appropriate legal basis.</p>
        </>
      )
    },
    {
      id: 'legal-basis',
      title: '5. Legal Basis for Processing',
      content: (
        <>
          <p>Where applicable data protection laws require a lawful basis, we may process personal information based on:</p>
          <BulletList items={[
            <><strong className="text-white">Consent:</strong> Where you have given permission for a specific activity, such as optional cookies or certain marketing communications.</>,
            <><strong className="text-white">Contractual Necessity:</strong> Where processing is required to respond to a service request or perform an agreement with you.</>,
            <><strong className="text-white">Legitimate Interests:</strong> Where processing is reasonably necessary for business operations, website security, service improvement, and relationship management, provided your rights do not override those interests.</>,
            <><strong className="text-white">Legal Obligations:</strong> Where processing is necessary to comply with applicable laws, tax requirements, accounting obligations, or lawful requests.</>,
            <><strong className="text-white">Other Lawful Grounds:</strong> Where another legal basis is permitted under applicable privacy legislation.</>,
          ]} />
        </>
      )
    },
    {
      id: 'cookies',
      title: '6. Cookies and Tracking Technologies',
      content: (
        <>
          <p>Our website may use cookies and similar technologies.</p>
          <p>Cookies are small files stored on your device that help websites operate and remember certain information.</p>
          <p>Depending on implementation, cookies may be used for the following purposes.</p>

          <SubHeading>6.1 Essential Cookies</SubHeading>
          <p>These support essential website functionality, security, and navigation.</p>

          <SubHeading>6.2 Analytics Cookies</SubHeading>
          <p>These may help us understand website traffic, visitor interactions, and technical performance.</p>

          <SubHeading>6.3 Functional Cookies</SubHeading>
          <p>These may remember certain user preferences and improve website functionality.</p>

          <SubHeading>6.4 Marketing Cookies</SubHeading>
          <p>Where implemented, these may be used to measure or personalize marketing activities.</p>

          <p>Non-essential cookies will be used only where the required consent or other lawful basis has been obtained.</p>
          <p>
            You may manage cookie preferences through the website&apos;s cookie settings, where available, or through your browser settings. See also our{' '}
            <button
              type="button"
              onClick={() => navigate('/cookie-policy')}
              className="text-cyan-400 underline hover:text-cyan-300 cursor-pointer"
            >
              Cookie Policy
            </button>.
          </p>
          <p>Disabling certain cookies may affect website functionality.</p>
        </>
      )
    },
    {
      id: 'sharing',
      title: '7. Sharing of Personal Information',
      content: (
        <>
          <p>Brixellabs does not sell personal information to third parties.</p>
          <p>However, we may share relevant information with trusted third parties when necessary for legitimate business purposes.</p>
          <p>These may include:</p>
          <BulletList items={[
            'Website hosting providers.',
            'Cloud infrastructure providers.',
            'Payment processing services.',
            'Email and communication providers.',
            'Project management platforms.',
            'Analytics providers.',
            'Security service providers.',
            'Software and API providers.',
            'Professional legal, accounting, or advisory services.',
          ]} />
          <p>Information will be shared only to the extent reasonably necessary for the relevant purpose.</p>
          <p>Where required, appropriate contractual and data protection safeguards will be used.</p>
        </>
      )
    },
    {
      id: 'international-transfers',
      title: '8. International Data Transfers',
      content: (
        <>
          <p>Brixellabs may work with clients and service providers located in different countries.</p>
          <p>As a result, personal information may be processed or stored outside the country in which it was originally collected.</p>
          <p>Where international transfers are subject to applicable data protection legislation, we will implement appropriate safeguards where required.</p>
          <p>Depending on the applicable law and circumstances, these safeguards may include:</p>
          <BulletList items={[
            'Appropriate contractual protections.',
            'Standard Contractual Clauses where applicable.',
            'Adequacy decisions where applicable.',
            'Other legally recognized transfer mechanisms.',
          ]} />
          <p>The specific arrangements will depend on the nature of the data, countries involved, and applicable legal requirements.</p>
        </>
      )
    },
    {
      id: 'data-retention',
      title: '9. Data Retention',
      content: (
        <>
          <p>We retain personal information only for as long as reasonably necessary for the purposes described in this policy.</p>
          <p>Retention periods may depend on:</p>
          <BulletList items={[
            'The nature of the information.',
            'The duration of the client relationship.',
            'Contractual obligations.',
            'Accounting and tax requirements.',
            'Legal obligations.',
            'Dispute resolution requirements.',
            'Security and fraud prevention needs.',
          ]} />
          <p>When information is no longer required, we will take reasonable steps to delete, anonymize, or securely dispose of it, subject to applicable legal requirements.</p>
        </>
      )
    },
    {
      id: 'data-security',
      title: '10. Data Security',
      content: (
        <>
          <p>Brixellabs takes reasonable technical and organizational measures to protect personal information against:</p>
          <BulletList items={[
            'Unauthorized access.',
            'Accidental disclosure.',
            'Loss or destruction.',
            'Unauthorized modification.',
            'Misuse.',
            'Security breaches.',
          ]} />
          <p>Depending on the services and systems involved, these measures may include:</p>
          <BulletList items={[
            'Access restrictions.',
            'Authentication controls.',
            'Secure communication practices.',
            'Appropriate encryption.',
            'Secure hosting configurations.',
            'Regular software updates.',
            'Limited access to project information.',
          ]} />
          <p>However, no method of internet transmission or electronic storage can be guaranteed to be completely secure.</p>
          <p>We cannot guarantee absolute security of information transmitted over the internet.</p>
        </>
      )
    },
    {
      id: 'client-project-data',
      title: '11. Client Project Data and Confidentiality',
      content: (
        <>
          <p>Information shared with Brixellabs for project execution will be used for the purposes agreed with the client.</p>
          <p>We aim to maintain confidentiality regarding:</p>
          <BulletList items={[
            'Business information.',
            'Unpublished products.',
            'Source code.',
            'Internal documents.',
            'Customer information.',
            'Credentials.',
            'Technical architecture.',
            'Commercial strategies.',
          ]} />
          <p>We do not intentionally disclose client project information to unrelated third parties.</p>
          <p>Where we use external tools or service providers to execute a project, relevant information may be shared as necessary for project delivery, subject to applicable confidentiality and data protection requirements.</p>
          <p>Separate NDAs and Data Processing Agreements may apply.</p>
        </>
      )
    },
    {
      id: 'ai-processing',
      title: '12. Artificial Intelligence and Automated Processing',
      content: (
        <>
          <p>Brixellabs provides AI engineering, machine learning, automation, and related services.</p>
          <p>Where AI tools or external AI providers are used in connection with a project, relevant project information may be processed by those systems.</p>
          <p>We will assess the appropriateness of such processing based on project requirements and applicable agreements.</p>
          <p>Clients should not submit highly sensitive personal information or confidential materials to third-party AI systems unless the relevant processing arrangements have been reviewed and authorized.</p>
          <p>Brixellabs does not intentionally use confidential client project materials to train publicly available AI models without appropriate authorization.</p>
          <p>Where a client commissions an AI-based system, the client is responsible for its intended use and compliance with applicable AI and data protection laws, subject to the responsibilities expressly agreed with Brixellabs.</p>
        </>
      )
    },
    {
      id: 'privacy-rights',
      title: '13. Your Privacy Rights',
      content: (
        <>
          <p>Depending on your country and applicable privacy legislation, you may have certain rights regarding your personal information.</p>
          <p>These rights may include:</p>
          <BulletList items={[
            <><strong className="text-white">Right of Access:</strong> Request a copy of personal information we hold about you.</>,
            <><strong className="text-white">Right to Rectification:</strong> Request correction of inaccurate or incomplete information.</>,
            <><strong className="text-white">Right to Erasure:</strong> Request deletion of personal information where legally applicable.</>,
            <><strong className="text-white">Right to Restrict Processing:</strong> Request limitations on certain processing activities.</>,
            <><strong className="text-white">Right to Object:</strong> Object to certain types of processing.</>,
            <><strong className="text-white">Right to Data Portability:</strong> Request your information in a structured, commonly used format where applicable.</>,
            <><strong className="text-white">Right to Withdraw Consent:</strong> Withdraw previously provided consent where processing relies on consent.</>,
            <><strong className="text-white">Right to Complain:</strong> Submit a complaint to the relevant data protection authority.</>,
          ]} />
          <p>These rights are subject to applicable legal exceptions and limitations.</p>
          <p>We may need to verify your identity before processing a privacy request.</p>
        </>
      )
    },
    {
      id: 'eea-uk-rights',
      title: '14. European Economic Area and United Kingdom Residents',
      content: (
        <>
          <p>If you are located in the European Economic Area (EEA) or United Kingdom, additional privacy protections may apply under GDPR or UK GDPR.</p>
          <p>Depending on the circumstances, you may have the right to:</p>
          <BulletList items={[
            'Access your personal information.',
            'Correct inaccurate information.',
            'Request erasure.',
            'Restrict processing.',
            'Object to processing.',
            'Request data portability.',
            'Withdraw consent.',
            'Lodge a complaint with your relevant supervisory authority.',
          ]} />
          <p>Where applicable, you may also have the right to receive information about international data transfers and relevant safeguards.</p>
        </>
      )
    },
    {
      id: 'us-state-rights',
      title: '15. California and Other US State Privacy Rights',
      content: (
        <>
          <p>Depending on applicable state privacy laws, residents of certain US states may have additional rights regarding their personal information.</p>
          <p>These may include rights to:</p>
          <BulletList items={[
            'Know what categories of personal information are collected.',
            'Request access to certain personal information.',
            'Request deletion.',
            'Request correction.',
            'Opt out of certain forms of targeted advertising or personal information sharing.',
            'Appeal certain privacy request decisions.',
          ]} />
          <p>Brixellabs does not sell personal information as described in applicable privacy laws.</p>
          <p>Where a particular state law applies, we will handle requests in accordance with that law.</p>
        </>
      )
    },
    {
      id: 'childrens-privacy',
      title: "16. Children's Privacy",
      content: (
        <>
          <p>Our website and professional services are not intentionally directed toward children under the age of 13.</p>
          <p>We do not knowingly collect personal information from children through our website without appropriate authorization.</p>
          <p>If you believe that a child has provided personal information to us without appropriate authorization, please contact us.</p>
          <p>We will take reasonable steps to investigate and address the matter.</p>
          <p>Where a service is specifically commissioned to process children&apos;s information, separate legal, parental authorization, and data protection arrangements may be necessary.</p>
        </>
      )
    },
    {
      id: 'third-party-links',
      title: '17. Third-Party Websites and External Links',
      content: (
        <>
          <p>Our website may contain links to third-party websites, services, or platforms.</p>
          <p>These external services operate under their own terms and privacy policies.</p>
          <p>Brixellabs is not responsible for the privacy practices, content, or security arrangements of independent third-party websites.</p>
          <p>We encourage visitors to review the privacy policies of external services before providing personal information.</p>
        </>
      )
    },
    {
      id: 'data-breaches',
      title: '18. Data Breaches and Security Incidents',
      content: (
        <>
          <p>If we become aware of a personal data breach involving information under our responsibility, we will assess the incident and take reasonable steps to contain and address it.</p>
          <p>Where required by applicable law, we will notify affected individuals and relevant authorities within the legally prescribed timeframe.</p>
          <p>Where Brixellabs processes personal information on behalf of a client, notification and cooperation obligations may also be governed by a separate Data Processing Agreement.</p>
        </>
      )
    },
    {
      id: 'policy-changes',
      title: '19. Changes to This Privacy Policy',
      content: (
        <>
          <p>We may update this Privacy Policy from time to time to reflect:</p>
          <BulletList items={[
            'Changes in our business operations.',
            'New services.',
            'Changes in technology.',
            'Changes in applicable laws.',
            'Updates to our data processing practices.',
          ]} />
          <p>The revised policy will be published on this page with an updated effective or last-updated date.</p>
          <p>For material changes, we will provide additional notice where required by applicable law.</p>
        </>
      )
    },
    {
      id: 'contact',
      title: '20. Contact Us',
      content: (
        <>
          <p>If you have any questions, concerns, or requests regarding this Privacy Policy or the personal information we process, please contact us.</p>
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
            <p><span className="text-white font-semibold">Subject Line:</span> Privacy Policy / Data Protection Request</p>
          </div>
          <p>We aim to respond to legitimate privacy requests within the timeframes required by applicable law.</p>
          <p className="text-white font-medium pt-1">
            Brixellabs is committed to handling personal information responsibly and maintaining appropriate privacy and confidentiality practices.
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
          Privacy Policy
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

      {/* Legal Hub Quick Links */}
      <div className="mt-14 pt-8 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <button
            onClick={() => navigate('/terms-of-service')}
            className="text-slate-400 hover:text-cyan-300 transition-colors underline cursor-pointer"
          >
            Terms &amp; Conditions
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
            Data Deletion Portal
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

export default PrivacyPolicyPage;
