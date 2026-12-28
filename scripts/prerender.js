import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const DIST_DIR = path.resolve(__dirname, '../dist');
const BASE_URL = 'https://brixellabs.com';

const ROUTES = [
  {
    path: '/',
    title: 'BrixelLabs: Design · Build · Automate | Tech & AI Solutions',
    description: 'Design · Build · Automate. Custom AI models, scalable web & mobile apps, Shopify store development, web scraping, and enterprise workflow automation.',
    canonical: `${BASE_URL}/`,
    h1: 'Built by Engineers. Driven by Results.',
    content: `
      <main id="main-content">
        <section>
          <h1>Built by Engineers. Driven by Results.</h1>
          <p>BrixelLabs is an independent engineering studio. We architect high-performance web applications, custom Shopify stores, and practical AI systems that drive measurable commercial ROI.</p>
          <nav aria-label="Quick Navigation">
            <a href="/services">Engineering Services</a> |
            <a href="/process">4-Stage Process</a> |
            <a href="/case-studies">Production Case Studies</a> |
            <a href="/about">About Engineering Team</a> |
            <a href="/contact">Schedule Free Consultation</a>
          </nav>
        </section>
        <section>
          <h2>Core Engineering Capabilities</h2>
          <ul>
            <li><strong>AI Engineering & Applied Machine Learning:</strong> Custom neural classification, predictive models, LangGraph agent swarms, and computer vision systems.</li>
            <li><strong>High-Scale Web & Mobile Applications:</strong> React, Next.js, Flutter, and Django microservices with sub-200ms API response times.</li>
            <li><strong>Automated Data Harvesting & Market Intelligence:</strong> Playwright/Scrapy distributed clusters for enterprise web scraping and competitive telemetry.</li>
            <li><strong>Custom Shopify & E-Commerce Engineering:</strong> Liquid theme optimization, headless storefronts, and automated inventory sync.</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }]
  },
  {
    path: '/services',
    title: 'Custom Software, Web, Mobile & AI Services | BrixelLabs',
    description: 'Explore BrixelLabs engineering services: UI/UX design, full-stack web & mobile apps, custom AI/ML models, computer vision, and workflow automation.',
    canonical: `${BASE_URL}/services`,
    h1: 'Engineering Capabilities Built for Commercial Scale',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Services</li>
          </ol>
        </nav>
        <h1>Engineering Capabilities Built for Commercial Scale</h1>
        <p>From custom predictive machine learning algorithms to sub-14ms computer vision inspection and high-concurrency React web apps, we build durable software that eliminates business bottlenecks.</p>
        <section>
          <h2>Our Specialized Technical Pillars</h2>
          <article>
            <h3>1. Custom AI & Machine Learning Solutions</h3>
            <p>Predictive analytics, continuous retraining pipelines, automated document parsing, and stateful multi-agent systems built with PyTorch, XGBoost, and LangGraph.</p>
          </article>
          <article>
            <h3>2. Full-Stack Web & Cross-Platform Mobile Applications</h3>
            <p>Production-grade architectures using React, Next.js, Tailwind CSS, Flutter, and Django REST/FastAPI backends with 99.99% uptime SLAs.</p>
          </article>
          <article>
            <h3>3. Real-Time Edge Computer Vision</h3>
            <p>Sub-14ms defect detection and object tracking using YOLOv8, YOLOv9, and NVIDIA TensorRT running on edge devices like NVIDIA Jetson Orin.</p>
          </article>
          <article>
            <h3>4. High-Throughput Web Scraping & Data Pipelines</h3>
            <p>Asynchronous scraping clusters with rotating proxy pools, CAPTCHA bypass, and automated PostgreSQL/BigQuery data warehouse loading.</p>
          </article>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }]
  },
  {
    path: '/services/shopify-development',
    title: 'Custom Shopify Development & E-Commerce Engineering | BrixelLabs',
    description: 'High-converting custom Shopify stores, Liquid theme engineering, headless Hydrogen commerce, sub-second load times, and custom checkout apps.',
    canonical: `${BASE_URL}/services/shopify-development`,
    h1: 'Custom Shopify Development & E-Commerce Engineering',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">Shopify Development</li>
          </ol>
        </nav>
        <h1>Custom Shopify Development & E-Commerce Engineering</h1>
        <p>BrixelLabs engineers high-performance, bespoke Shopify stores built from scratch with clean Liquid code, custom checkout extensions, headless Hydrogen architectures, and zero third-party app bloat.</p>
        <section>
          <h2>Core Shopify Capabilities</h2>
          <ul>
            <li>Bespoke Liquid Theme Engineering & Pixel-Perfect Responsive UI</li>
            <li>Headless Shopify Storefronts with React, Next.js, and Hydrogen</li>
            <li>Custom Private Shopify Apps for ERP, Warehouse & Inventory Sync</li>
            <li>Checkout Extensibility, Custom Bundles & Shopify Functions</li>
            <li>Core Web Vitals Optimization & Sub-Second Mobile Page Speeds</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'Shopify Development', url: `${BASE_URL}/services/shopify-development` }]
  },
  {
    path: '/services/ai-chatbots',
    title: 'AI Chatbot Development & Conversational Assistants | BrixelLabs',
    description: 'Production-ready AI chatbots for WhatsApp, Telegram, and web. Custom LLMs, verified document RAG, sub-second replies, and seamless human agent handover.',
    canonical: `${BASE_URL}/services/ai-chatbots`,
    h1: 'AI Chatbot Development & Conversational Virtual Assistants',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">AI Chatbots</li>
          </ol>
        </nav>
        <h1>AI Chatbot Development & Conversational Virtual Assistants</h1>
        <p>BrixelLabs develops intelligent conversational systems anchored strictly to your business PDFs, product catalogs, and databases. Every response is grounded in truth, with automated sentiment analysis and smooth human agent escalation.</p>
        <section>
          <h2>Core Chatbot Capabilities</h2>
          <ul>
            <li>Official Meta WhatsApp Cloud API Direct Integration</li>
            <li>Document-Grounded RAG (Retrieval-Augmented Generation) with Vector Search</li>
            <li>CRM, Calendar & Database Synchronization (HubSpot, Salesforce, PostgreSQL)</li>
            <li>Context-Aware Multilingual Natural Language Processing</li>
            <li>Live Human Supervisor Console & Instant Fallback Handover</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'AI Chatbots', url: `${BASE_URL}/services/ai-chatbots` }]
  },
  {
    path: '/services/computer-vision',
    title: 'Computer Vision Solutions & Edge AI Camera Inspection | BrixelLabs',
    description: 'Industrial computer vision systems, sub-14ms defect detection, YOLOv8/YOLOv9 object tracking, edge deployment on NVIDIA Jetson, and automated visual QA.',
    canonical: `${BASE_URL}/services/computer-vision`,
    h1: 'Computer Vision Solutions & Real-Time Edge AI Inspection',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">Computer Vision</li>
          </ol>
        </nav>
        <h1>Computer Vision Solutions & Real-Time Edge AI Inspection</h1>
        <p>We train proprietary neural architectures tailored specifically to your visual datasets. Models are compiled into optimized TensorRT engines and deployed directly on edge devices (NVIDIA Jetson, industrial IPCs) with sub-14ms latency.</p>
        <section>
          <h2>Core Vision Capabilities</h2>
          <ul>
            <li>Real-Time Defect Inspection & High-Speed Quality Assurance (up to 120 FPS)</li>
            <li>Multi-Object Tracking & High-Accuracy Industrial Counting (ByteTrack)</li>
            <li>Custom YOLOv8 / YOLOv9 Fine-Tuning & Synthetic Data Augmentation</li>
            <li>NVIDIA TensorRT Edge Compilation (FP16/INT8 Quantization)</li>
            <li>Basler, FLIR & Industrial GigE Vision Hardware Camera Integration</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'Computer Vision', url: `${BASE_URL}/services/computer-vision` }]
  },
  {
    path: '/services/web-development',
    title: 'Custom Web Development & Cloud SaaS Engineering | BrixelLabs',
    description: 'Full-stack web applications, React & Next.js architectures, Django microservices, sub-200ms API response times, and scalable enterprise web platforms.',
    canonical: `${BASE_URL}/services/web-development`,
    h1: 'Custom Full-Stack Web Development & High-Scale Cloud SaaS',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">Web Development</li>
          </ol>
        </nav>
        <h1>Custom Full-Stack Web Development & High-Scale Cloud SaaS</h1>
        <p>BrixelLabs architects full-stack web applications using React, Next.js, Django, and PostgreSQL engineered for enterprise reliability, high conversion rates, and sub-200ms API response times.</p>
        <section>
          <h2>Core Web Capabilities</h2>
          <ul>
            <li>Custom React & Next.js Web Applications & Client Portals</li>
            <li>High-Scale Python Django & FastAPI Microservice Backends</li>
            <li>PostgreSQL Database Schema Modeling & Redis In-Memory Caching</li>
            <li>Progressive Web Apps (PWAs) with Offline Caching</li>
            <li>Enterprise Security, OAuth 2.0 & Role-Based Access Control (RBAC)</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'Web Development', url: `${BASE_URL}/services/web-development` }]
  },
  {
    path: '/services/ai-agents',
    title: 'Autonomous AI Agents & LangGraph Workflow Automation | BrixelLabs',
    description: 'Stateful multi-agent systems, LangGraph swarms, autonomous tool-calling loops, document synthesis, and self-operating AI business automations.',
    canonical: `${BASE_URL}/services/ai-agents`,
    h1: 'Autonomous AI Agents & Enterprise Workflow Automations',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">AI Agents</li>
          </ol>
        </nav>
        <h1>Autonomous AI Agents & Enterprise Workflow Automations</h1>
        <p>BrixelLabs architects autonomous multi-agent systems using LangGraph and LangChain that collaborate, critique each other, call external APIs, and execute end-to-end business operations autonomously.</p>
        <section>
          <h2>Core AI Agent Capabilities</h2>
          <ul>
            <li>LangGraph State Machine Multi-Agent Orchestration</li>
            <li>Autonomous Tool-Calling, Web Research & SQL Database Queries</li>
            <li>Self-Correction, Automated Verification & Critique Loops</li>
            <li>Automated Long-Form Document & Technical Synthesis</li>
            <li>Persistent PostgreSQL State Checkpointing & Audit Logging</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'AI Agents', url: `${BASE_URL}/services/ai-agents` }]
  },
  {
    path: '/services/web-scraping',
    title: 'Enterprise Web Scraping & Automated Data Pipelines | BrixelLabs',
    description: 'Industrial web scraping clusters, Playwright/Scrapy automation, Cloudflare Turnstile bypass, rotating proxy pools, and structured ETL database loading.',
    canonical: `${BASE_URL}/services/web-scraping`,
    h1: 'Enterprise Web Scraping & Automated Data Extraction Pipelines',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">Web Scraping</li>
          </ol>
        </nav>
        <h1>Enterprise Web Scraping & Automated Data Extraction Pipelines</h1>
        <p>BrixelLabs develops industrial-grade scraping infrastructure utilizing Playwright, Scrapy, and rotating residential IP pools to harvest high-volume records with 99%+ reliability and clean structured database insertion.</p>
        <section>
          <h2>Core Scraping Capabilities</h2>
          <ul>
            <li>High-Throughput Asynchronous Crawling Clusters (Scrapy, aiohttp)</li>
            <li>Headless Browser Single-Page App (SPA) Rendering (Playwright, Puppeteer)</li>
            <li>Cloudflare Turnstile, Perimeter Firewalls & Anti-Bot Bypass</li>
            <li>Scheduled Incremental Cron Extraction Pipelines</li>
            <li>Automated Data Cleansing, Normalization & PostgreSQL/BigQuery Sync</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'Web Scraping', url: `${BASE_URL}/services/web-scraping` }]
  },
  {
    path: '/services/mobile-development',
    title: 'Mobile App Development (iOS & Android) | BrixelLabs',
    description: 'Production-grade cross-platform mobile apps built with Flutter and React Native. Smooth 60 FPS animations, native hardware access, and offline-first cloud sync.',
    canonical: `${BASE_URL}/services/mobile-development`,
    h1: 'Mobile App Development for iOS & Android (Flutter & React Native)',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">Mobile Development</li>
          </ol>
        </nav>
        <h1>Mobile App Development for iOS & Android (Flutter & React Native)</h1>
        <p>BrixelLabs engineers high-performance cross-platform mobile applications using Flutter and React Native that deliver 100% native look-and-feel, hardware sensor access, and seamless app store releases.</p>
        <section>
          <h2>Core Mobile Capabilities</h2>
          <ul>
            <li>Cross-Platform Flutter & React Native Single-Codebase Engineering</li>
            <li>Native Device Hardware & Sensor Integration (Camera, BLE, GPS, NFC)</li>
            <li>Offline-First SQLite Architecture with Automated Cloud Reconciliation</li>
            <li>Push Notifications (FCM) & Universal Deep Linking</li>
            <li>Apple App Store & Google Play Store Submission Management</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'Mobile Development', url: `${BASE_URL}/services/mobile-development` }]
  },
  {
    path: '/services/api-development',
    title: 'High-Throughput API Development & System Integration | BrixelLabs',
    description: 'High-performance REST & GraphQL APIs, microservice architectures, sub-50ms endpoint latencies, rate limiting, and legacy enterprise integrations.',
    canonical: `${BASE_URL}/services/api-development`,
    h1: 'High-Throughput API Development & System Integration',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">API Development</li>
          </ol>
        </nav>
        <h1>High-Throughput API Development & System Integration</h1>
        <p>BrixelLabs designs and deploys high-throughput RESTful and GraphQL APIs using FastAPI, Django, and Node.js built for sub-50ms response times, automated OpenAPI documentation, and strict security.</p>
        <section>
          <h2>Core API Capabilities</h2>
          <ul>
            <li>Custom RESTful & GraphQL High-Speed API Engineering</li>
            <li>Legacy Enterprise System Integration & Database Bridges</li>
            <li>Real-Time WebSockets & Event Streaming Hubs</li>
            <li>Token Bucket Rate Limiting, DDoS Defense & OWASP Security</li>
            <li>Self-Documenting Interactive OpenAPI (Swagger) Sandbox Specs</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'API Development', url: `${BASE_URL}/services/api-development` }]
  },
  {
    path: '/services/ui-ux-design',
    title: 'UI/UX Design & Design Token Systems | BrixelLabs',
    description: 'Human-centered UI/UX design, interactive Figma prototypes, design token systems, user research, wireframing, and conversion-optimized interfaces.',
    canonical: `${BASE_URL}/services/ui-ux-design`,
    h1: 'UI/UX Design, Interactive Prototypes & Scalable Design Systems',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">UI/UX Design</li>
          </ol>
        </nav>
        <h1>UI/UX Design, Interactive Prototypes & Scalable Design Systems</h1>
        <p>BrixelLabs delivers human-centered UI/UX design from discovery research and user journey mapping to interactive Figma prototypes and scalable design token systems that seamlessly translate into production code.</p>
        <section>
          <h2>Core UI/UX Capabilities</h2>
          <ul>
            <li>User Research, Customer Journey Mapping & Friction Audit</li>
            <li>Low-Fidelity Wireframing & Information Architecture</li>
            <li>Pixel-Perfect Clickable Figma Interactive Prototypes</li>
            <li>Scalable Atomic Design Systems & Token Architecture (Tailwind CSS aligned)</li>
            <li>WCAG 2.1 AA/AAA Accessibility & Multi-Device Usability Calibration</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'UI/UX Design', url: `${BASE_URL}/services/ui-ux-design` }]
  },
  {
    path: '/services/custom-software',
    title: 'Custom Software & Cloud SaaS Development | BrixelLabs',
    description: 'End-to-end bespoke software engineering, multi-tenant SaaS architectures, distributed microservices, 99.99% uptime, and scalable cloud databases.',
    canonical: `${BASE_URL}/services/custom-software`,
    h1: 'Custom Software & Cloud-Native SaaS Engineering',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">Custom Software</li>
          </ol>
        </nav>
        <h1>Custom Software & Cloud-Native SaaS Engineering</h1>
        <p>BrixelLabs engineers custom, proprietary software systems and multi-tenant SaaS platforms tailored to your business rules, built for durability, security, and exponential commercial growth.</p>
        <section>
          <h2>Core Software Capabilities</h2>
          <ul>
            <li>Multi-Tenant SaaS Platform Architecture & Automated Client Provisioning</li>
            <li>Custom Internal ERP, CRM & Operational Business Systems</li>
            <li>High-Concurrency Cloud Microservices with Docker Containerization</li>
            <li>Legacy Software Modernization & Zero-Downtime Migration</li>
            <li>100% Intellectual Property Ownership & Dedicated SLA Maintenance</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'Custom Software', url: `${BASE_URL}/services/custom-software` }]
  },
  {
    path: '/services/machine-learning',
    title: 'Custom AI & Applied Machine Learning Solutions | BrixelLabs',
    description: 'Predictive machine learning models, custom neural networks, automated retraining pipelines, XGBoost, PyTorch, and production AI deployments.',
    canonical: `${BASE_URL}/services/machine-learning`,
    h1: 'Custom AI & Applied Machine Learning Solutions',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">Machine Learning</li>
          </ol>
        </nav>
        <h1>Custom AI & Applied Machine Learning Solutions</h1>
        <p>BrixelLabs engineers custom machine learning models trained specifically on your company data using PyTorch, Scikit-Learn, and XGBoost to predict customer churn, automate underwriting, and forecast demand.</p>
        <section>
          <h2>Core ML Capabilities</h2>
          <ul>
            <li>Predictive Customer Churn, LTV & Behavioral Forecasting</li>
            <li>Time-Series Demand Forecasting & Inventory Optimization (Prophet, XGBoost)</li>
            <li>Automated Natural Language Document Parsing & Text Classification</li>
            <li>Production Continuous MLOps Retraining Pipelines & Drift Telemetry</li>
            <li>Private On-Premise Model Training with Zero Data Leaks</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'Machine Learning', url: `${BASE_URL}/services/machine-learning` }]
  },
  {
    path: '/services/data-analytics',
    title: 'Data Analytics & Custom Executive KPI Dashboards | BrixelLabs',
    description: 'Transform raw database records into executive clarity. Python data science, advanced Excel models, PostgreSQL/SQL analytics, and automated dashboards.',
    canonical: `${BASE_URL}/services/data-analytics`,
    h1: 'Data Analytics, SQL Reporting & Executive KPI Dashboards',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/services">Services</a></li> /
            <li aria-current="page">Data Analytics</li>
          </ol>
        </nav>
        <h1>Data Analytics, SQL Reporting & Executive KPI Dashboards</h1>
        <p>BrixelLabs transforms fragmented numbers into clean statistical models, automated KPI dashboards, and high-clarity reporting decks built with Python, SQL, and Microsoft Excel.</p>
        <section>
          <h2>Core Analytics Capabilities</h2>
          <ul>
            <li>Python Statistical Modeling & Automated Data Wrangling (Pandas, NumPy)</li>
            <li>Complex SQL Query Optimization, Indexing & Materialized Views</li>
            <li>Advanced Multi-Scenario Dynamic Excel Financial Models</li>
            <li>Interactive Real-Time Web KPI Dashboards with Custom Filters</li>
            <li>Automated Reconciliation Pipelines & Discrepancy Auditing</li>
          </ul>
        </section>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Services', url: `${BASE_URL}/services` }, { name: 'Data Analytics', url: `${BASE_URL}/services/data-analytics` }]
  },
  {
    path: '/process',
    title: 'Our Engineering Process & 4-Stage Agile Framework | BrixelLabs',
    description: 'Discover how BrixelLabs delivers successful digital products: 4-stage agile framework from Discover & Scope to Design, Build, and Launch with 24/7 SLA.',
    canonical: `${BASE_URL}/process`,
    h1: 'Our 4-Stage Agile Engineering Framework',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Process</li>
          </ol>
        </nav>
        <h1>Our 4-Stage Agile Engineering Framework</h1>
        <p>We eliminate agency bloat and delivery delays with a transparent 4-stage development process: Discover & Scope, Design Architecture, Build in Sprints, and Launch with 30-Day Warranty.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Process', url: `${BASE_URL}/process` }]
  },
  {
    path: '/case-studies',
    title: 'Case Studies & Production AI Deployments | BrixelLabs',
    description: 'Explore verified client case studies: Agentic AI assistants, real-time computer vision defect inspection, parental safety platforms, and predictive e-commerce ML.',
    canonical: `${BASE_URL}/case-studies`,
    h1: 'Verified Production Deployments & Case Studies',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Case Studies</li>
          </ol>
        </nav>
        <h1>Verified Production Deployments & Case Studies</h1>
        <p>Explore real-world case studies demonstrating how BrixelLabs engineers and deploys high-scale AI, computer vision, and distributed software systems.</p>
        <ul>
          <li><a href="/case-studies/noesis">Noesis: Multi-Agent AI Study Assistant</a></li>
          <li><a href="/case-studies/the-watcher">The Watcher: AI Child Safety & Real-Time Content Filter</a></li>
          <li><a href="/case-studies/frontdesk-ai">FrontDesk AI: Autonomous WhatsApp Booking Bot</a></li>
          <li><a href="/case-studies/threadeye">ThreadEye: Industrial Real-Time Fabric Defect Inspection (99.8% Accuracy)</a></li>
          <li><a href="/case-studies/getscry">GetScry: Real-Time Visitor Intent Intelligence & Purchase Prediction</a></li>
        </ul>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Case Studies', url: `${BASE_URL}/case-studies` }]
  },
  {
    path: '/case-studies/noesis',
    title: 'Noesis Case Study: AI-Powered Study Assistant | BrixelLabs',
    description: 'Deep dive into Noesis: LangGraph stateful multi-agent system with dual-engine web search, level-adapted study notes, and interactive quizzes with HITL calibration.',
    canonical: `${BASE_URL}/case-studies/noesis`,
    h1: 'Noesis: Autonomous AI Study & Learning Assistant',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/case-studies">Case Studies</a></li> /
            <li aria-current="page">Noesis</li>
          </ol>
        </nav>
        <h1>Noesis: Autonomous AI Study & Learning Assistant</h1>
        <p>A multi-agent autonomous learning platform using LangGraph stateful swarms, Tavily + DuckDuckGo dual-engine search, and adaptive flashcard generation for over 50,000 active students.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Case Studies', url: `${BASE_URL}/case-studies` }, { name: 'Noesis', url: `${BASE_URL}/case-studies/noesis` }]
  },
  {
    path: '/case-studies/the-watcher',
    title: 'The Watcher Case Study: AI Child Safety Platform | BrixelLabs',
    description: 'Case study on The Watcher: AI-driven parental safety platform with real-time content filtering, zero battery drain, and cross-platform mobile monitoring.',
    canonical: `${BASE_URL}/case-studies/the-watcher`,
    h1: 'The Watcher: AI-Powered Family Digital Safety',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/case-studies">Case Studies</a></li> /
            <li aria-current="page">The Watcher</li>
          </ol>
        </nav>
        <h1>The Watcher: AI-Powered Family Digital Safety</h1>
        <p>Real-time on-device content filtering and anomaly detection for Flutter mobile apps, analyzing outgoing/incoming media with sub-50ms latency and zero server-side storage of private media.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Case Studies', url: `${BASE_URL}/case-studies` }, { name: 'The Watcher', url: `${BASE_URL}/case-studies/the-watcher` }]
  },
  {
    path: '/case-studies/frontdesk-ai',
    title: 'FrontDesk AI Case Study: WhatsApp Booking Assistant | BrixelLabs',
    description: 'Smart WhatsApp assistant managing appointment bookings, calendar scheduling, and customer FAQs in Roman Urdu & English with instant response times.',
    canonical: `${BASE_URL}/case-studies/frontdesk-ai`,
    h1: 'FrontDesk AI: Autonomous WhatsApp Booking Agent',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/case-studies">Case Studies</a></li> /
            <li aria-current="page">FrontDesk AI</li>
          </ol>
        </nav>
        <h1>FrontDesk AI: Autonomous WhatsApp Booking Agent</h1>
        <p>Enterprise WhatsApp Business Cloud API integration using FastAPI and Claude 3.5 Sonnet to schedule clinic appointments, manage cancellations, and sync real-time Google Calendar bookings.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Case Studies', url: `${BASE_URL}/case-studies` }, { name: 'FrontDesk AI', url: `${BASE_URL}/case-studies/frontdesk-ai` }]
  },
  {
    path: '/case-studies/threadeye',
    title: 'ThreadEye Case Study: Real-Time Fabric Defect Detection | BrixelLabs',
    description: 'Industrial computer vision system powered by YOLOv8 and NVIDIA Jetson edge AI, inspecting textile fabric with 99.8% accuracy at sub-14ms latency.',
    canonical: `${BASE_URL}/case-studies/threadeye`,
    h1: 'ThreadEye: Real-Time Industrial Fabric Defect Detection',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/case-studies">Case Studies</a></li> /
            <li aria-current="page">ThreadEye</li>
          </ol>
        </nav>
        <h1>ThreadEye: Real-Time Industrial Fabric Defect Detection</h1>
        <p>NVIDIA Jetson edge deployment utilizing custom-trained YOLOv8 instance segmentation to detect weaving holes, oil stains, and mispicks at 45 meters per minute with 99.8% precision.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Case Studies', url: `${BASE_URL}/case-studies` }, { name: 'ThreadEye', url: `${BASE_URL}/case-studies/threadeye` }]
  },
  {
    path: '/case-studies/getscry',
    title: 'GetScry Case Study: Real-Time Visitor Intent Intelligence | BrixelLabs',
    description: 'Predictive e-commerce AI system using XGBoost and SHAP explainability to predict purchase intent in real time under 35ms.',
    canonical: `${BASE_URL}/case-studies/getscry`,
    h1: 'GetScry: Real-Time Visitor Intent Intelligence',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li><a href="/case-studies">Case Studies</a></li> /
            <li aria-current="page">GetScry</li>
          </ol>
        </nav>
        <h1>GetScry: Real-Time Visitor Intent Intelligence</h1>
        <p>High-speed e-commerce visitor telemetry pipeline processing clickstream events into sub-35ms purchase propensity scores with live dynamic discount triggers.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Case Studies', url: `${BASE_URL}/case-studies` }, { name: 'GetScry', url: `${BASE_URL}/case-studies/getscry` }]
  },
  {
    path: '/about',
    title: 'About Us & Engineering Team | BrixelLabs',
    description: 'Learn about BrixelLabs: A remote-first engineering studio delivering end-to-end UI/UX, AI, automation, and data pipelines for modern high-growth businesses.',
    canonical: `${BASE_URL}/about`,
    h1: 'Engineering Studio Built by Systems Architects',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">About Us</li>
          </ol>
        </nav>
        <h1>Engineering Studio Built by Systems Architects</h1>
        <p>BrixelLabs is an independent engineering studio founded by experienced systems architects. We build production-ready digital products with 100% intellectual property ownership transferred to clients on day one.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'About', url: `${BASE_URL}/about` }]
  },
  {
    path: '/contact',
    title: 'Contact Us & Schedule Free Consultation | BrixelLabs',
    description: 'Get in touch with BrixelLabs senior engineers for your AI, web development, computer vision, or workflow automation project. 24-hour response time.',
    canonical: `${BASE_URL}/contact`,
    h1: 'Contact Our Senior Engineering Team',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Contact</li>
          </ol>
        </nav>
        <h1>Contact Our Senior Engineering Team</h1>
        <p>Schedule a technical discovery call with our senior engineering leads. We review requirements, design architecture options, and deliver scoping estimates within 24 hours.</p>
        <p>Direct Email: <a href="mailto:brixellabs@gmail.com">brixellabs@gmail.com</a> | WhatsApp: +92 344 9254864</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Contact', url: `${BASE_URL}/contact` }]
  },
  {
    path: '/privacy-policy',
    title: 'Privacy Policy | BrixelLabs',
    description: 'BrixelLabs Privacy Policy (Effective December 28, 2026): How we collect, use, protect, retain, and transfer personal information, plus GDPR, UK GDPR, and US privacy rights.',
    canonical: `${BASE_URL}/privacy-policy`,
    h1: 'Privacy Policy | BrixelLabs',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Privacy Policy</li>
          </ol>
        </nav>
        <h1>Privacy Policy</h1>
        <p>Brixellabs Privacy Policy (Effective Date: December 28, 2026) explaining what personal information we collect, how we use and protect it, international data transfers, AI processing, retention, and privacy rights.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Privacy Policy', url: `${BASE_URL}/privacy-policy` }]
  },
  {
    path: '/terms-of-service',
    title: 'Terms & Conditions | BrixelLabs',
    description: 'BrixelLabs Terms & Conditions (Effective December 28, 2026): Custom project pricing, milestone payments, IP ownership, warranties, refunds, and international client terms.',
    canonical: `${BASE_URL}/terms-of-service`,
    h1: 'Terms & Conditions | BrixelLabs',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Terms &amp; Conditions</li>
          </ol>
        </nav>
        <h1>Terms &amp; Conditions</h1>
        <p>Brixellabs Terms &amp; Conditions (Effective Date: December 28, 2026) covering international clients, minimum project budget, milestone payments, intellectual property rights, warranties, refunds, dispute resolution, and governing law.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Terms & Conditions', url: `${BASE_URL}/terms-of-service` }]
  },
  {
    path: '/refund-policy',
    title: 'Refund & Cancellation Policy | BrixelLabs',
    description: 'BrixelLabs Refund & Cancellation Policy (Effective December 28, 2026): Clear conditions for advance payments, milestones, cancellations, defect correction, and processing times.',
    canonical: `${BASE_URL}/refund-policy`,
    h1: 'Refund & Cancellation Policy | BrixelLabs',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Refund &amp; Cancellation Policy</li>
          </ol>
        </nav>
        <h1>Refund &amp; Cancellation Policy</h1>
        <p>Brixellabs Refund &amp; Cancellation Policy (Effective Date: December 28, 2026) covering advance payments, milestone refunds, project cancellations, defect correction, processing times, and dispute resolution.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Refund & Cancellation Policy', url: `${BASE_URL}/refund-policy` }]
  },
  {
    path: '/cookie-policy',
    title: 'Cookie Policy & Consent Settings | BrixelLabs',
    description: 'Inspect BrixelLabs cookie usage, zero ad tracking guarantee, and manage your browser consent preferences.',
    canonical: `${BASE_URL}/cookie-policy`,
    h1: 'Cookie Policy & Consent Controls',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Cookie Policy</li>
          </ol>
        </nav>
        <h1>Cookie Policy & Consent Controls</h1>
        <p>We do not deploy third-party advertising trackers or sell browsing data. Inspect functional cookies and manage your consent preferences at any time.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Cookie Policy', url: `${BASE_URL}/cookie-policy` }]
  },
  {
    path: '/data-deletion',
    title: 'Data Deletion Request Portal (GDPR / CCPA) | BrixelLabs',
    description: 'Submit an instant self-service request to permanently delete personal data and records in compliance with GDPR Art. 17 and CCPA.',
    canonical: `${BASE_URL}/data-deletion`,
    h1: 'Self-Service Data Deletion Portal',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Data Deletion</li>
          </ol>
        </nav>
        <h1>Self-Service Data Deletion Portal</h1>
        <p>Submit a formal data erasure request under GDPR Article 17 and CCPA. All corresponding records, communication history, and associated logs are purged within 30 days.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Data Deletion', url: `${BASE_URL}/data-deletion` }]
  },
  {
    path: '/unsubscribe',
    title: 'Email Preferences & Unsubscribe | BrixelLabs',
    description: 'Manage your email preferences or instantly unsubscribe from BrixelLabs engineering updates and newsletters.',
    canonical: `${BASE_URL}/unsubscribe`,
    h1: 'Email Preferences & One-Click Unsubscribe',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Unsubscribe</li>
          </ol>
        </nav>
        <h1>Email Preferences & One-Click Unsubscribe</h1>
        <p>Opt out of technical newsletters, case study briefings, or product updates with one click. Your email will be removed instantly.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Unsubscribe', url: `${BASE_URL}/unsubscribe` }]
  },
  {
    path: '/thank-you',
    title: 'Inquiry Received | BrixelLabs',
    description: 'Thank you for reaching out to BrixelLabs. Our senior engineering leads will review your inquiry and connect within 24 hours.',
    canonical: `${BASE_URL}/thank-you`,
    h1: 'Inquiry Received & Logged',
    content: `
      <main id="main-content">
        <nav aria-label="Breadcrumb">
          <ol>
            <li><a href="/">Home</a></li> /
            <li aria-current="page">Thank You</li>
          </ol>
        </nav>
        <h1>Inquiry Received & Logged</h1>
        <p>Thank you for submitting your project inquiry. One of our senior engineering leads will review your architecture requirements and contact you within 24 hours.</p>
        <p>Need urgent technical assistance? Call <a href="tel:+923449254864">+92 344 9254864</a> or message us on WhatsApp.</p>
      </main>
    `,
    breadcrumbs: [{ name: 'Home', url: `${BASE_URL}/` }, { name: 'Thank You', url: `${BASE_URL}/thank-you` }]
  }
];

function prerender() {
  const templatePath = path.join(DIST_DIR, 'index.html');
  if (!fs.existsSync(templatePath)) {
    console.error('Error: dist/index.html not found! Run "npm run build" first.');
    process.exit(1);
  }

  const baseHtml = fs.readFileSync(templatePath, 'utf-8');
  console.log(`Starting SSG Pre-rendering for ${ROUTES.length} routes...`);

  ROUTES.forEach(route => {
    let html = baseHtml;

    // 1. Replace Title Tag
    html = html.replace(/<title>.*?<\/title>/s, `<title>${route.title}</title>`);

    // 2. Replace Meta Description
    html = html.replace(
      /<meta\s+name=["']description["']\s+content=["'][^"']*["']\s*\/?>/i,
      `<meta name="description" content="${route.description}" />`
    );

    // 3. Replace Canonical Link
    html = html.replace(
      /<link\s+rel=["']canonical["']\s+href=["'][^"']*["']\s*\/?>/i,
      `<link rel="canonical" href="${route.canonical}" />`
    );

    // 4. Update Open Graph Title & Description & URL
    html = html.replace(
      /<meta\s+property=["']og:title["']\s+content=["'][^"']*["']\s*\/?>/i,
      `<meta property="og:title" content="${route.title}" />`
    );
    html = html.replace(
      /<meta\s+property=["']og:description["']\s+content=["'][^"']*["']\s*\/?>/i,
      `<meta property="og:description" content="${route.description}" />`
    );
    html = html.replace(
      /<meta\s+property=["']og:url["']\s+content=["'][^"']*["']\s*\/?>/i,
      `<meta property="og:url" content="${route.canonical}" />`
    );

    // 5. Update Twitter Title & Description
    html = html.replace(
      /<meta\s+name=["']twitter:title["']\s+content=["'][^"']*["']\s*\/?>/i,
      `<meta name="twitter:title" content="${route.title}" />`
    );
    html = html.replace(
      /<meta\s+name=["']twitter:description["']\s+content=["'][^"']*["']\s*\/?>/i,
      `<meta name="twitter:description" content="${route.description}" />`
    );

    // 6. Ensure index, follow robots directive
    html = html.replace(
      /<meta\s+name=["']robots["']\s+content=["'][^"']*["']\s*\/?>/i,
      `<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1" />`
    );

    // 7. Inject Breadcrumbs Schema
    const breadcrumbsJson = JSON.stringify({
      "@context": "https://schema.org",
      "@type": "BreadcrumbList",
      "itemListElement": route.breadcrumbs.map((b, idx) => ({
        "@type": "ListItem",
        "position": idx + 1,
        "name": b.name,
        "item": b.url
      }))
    });

    const breadcrumbsScript = `<script type="application/ld+json" id="static-breadcrumb-schema">${breadcrumbsJson}</script>`;
    html = html.replace('</head>', `  ${breadcrumbsScript}\n</head>`);

    // 8. Place static semantic HTML inside <noscript> so users never see an unstyled text flash before React loads
    html = html.replace('</body>', `  <noscript>${route.content}</noscript>\n</body>`);

    // Write file
    let targetDir = DIST_DIR;
    if (route.path !== '/') {
      targetDir = path.join(DIST_DIR, route.path.replace(/^\//, ''));
      if (!fs.existsSync(targetDir)) {
        fs.mkdirSync(targetDir, { recursive: true });
      }
    }

    const targetFile = path.join(targetDir, 'index.html');
    fs.writeFileSync(targetFile, html, 'utf-8');
    console.log(`Pre-rendered route [${route.path}] -> ${path.relative(DIST_DIR, targetFile)}`);
  });

  console.log(`SSG Pre-rendering completed successfully for all ${ROUTES.length} routes!`);
}

prerender();
