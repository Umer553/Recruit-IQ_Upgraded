"""
Golden-set source texts: 5 job descriptions and 30 synthetic resumes.

Every person, employer and contact detail is invented. Resumes are written to
be realistic and deliberately include hard cases: synonyms the vocabulary
does not know, undated roles, adjacent roles, career changers, over- and
under-qualified candidates. The intended difficulty of each resume is NOT
recorded anywhere, so it cannot bias the human labels.
"""

JOBS = {
    "J1": ("ml_engineer", """Machine Learning Engineer - Fintech (Karachi, hybrid)

About the role
You will build, ship and monitor models that score loan applications in real time.

What you'll need
- 3+ years of professional experience building machine learning systems
- Strong Python; PyTorch or TensorFlow
- Deploying models with Docker and Kubernetes
- SQL and experience with data pipelines (Airflow or similar)

Nice to have
- MLOps tooling such as MLflow
- Experience with NLP
"""),
    "J2": ("data_analyst", """Data Analyst

We're looking for a Data Analyst to turn retail sales data into decisions for our category managers.

Requirements:
- 2-4 years of experience in a data analysis role
- Advanced SQL and Excel
- Dashboards in Power BI or Tableau
- Clear communication with non-technical stakeholders

Preferred:
- Python (pandas) for automation
- Statistics and A/B testing
"""),
    "J3": ("accountant", """Accountant (Manufacturing)

Our finance team in Lahore needs an Accountant to own month-end close and statutory reporting.

Requirements
- ACCA qualified (part-qualified considered)
- At least 3 years of post-qualification experience
- IFRS financial reporting and audit support
- SAP or another ERP
- Payroll and tax compliance

Nice to have
- QuickBooks
- Cost accounting in a manufacturing setting
"""),
    "J4": ("registered_nurse", """Registered Nurse - Acute Medical Ward

City General Hospital is recruiting a Registered Nurse for a 32-bed acute medical ward.

Requirements:
- Current RN registration
- 2+ years of acute care experience
- BLS (ACLS preferred)
- Medication administration and patient education
- Electronic health records documentation

Desirable:
- Wound care or infection control link-nurse experience
"""),
    "J5": ("hr_generalist", """HR Generalist

Join a 400-person logistics company as our HR Generalist, supporting managers on
recruitment, onboarding and employee relations.

Requirements
- 3-5 years of HR experience
- End-to-end recruitment and onboarding
- Employee relations and knowledge of labor law
- HRIS administration
- Payroll coordination

Bonus
- CIPD qualification
- Performance management projects
"""),
}

# resume id -> (job id, text)
RESUMES = {
    # ------------------------------------------------------------------ J1
    "G01": ("J1", """Hamza Qureshi
hamza.qureshi@example.com | Karachi, Pakistan

PROFILE
Machine learning engineer focused on credit risk models in production.

EXPERIENCE
Machine Learning Engineer, Tamarind Pay | Mar 2022 - Present
- Built PyTorch models for fraud and credit scoring serving 3M requests a day.
- Packaged models with Docker and deployed them on Kubernetes with canary releases.
- Orchestrated feature pipelines in Airflow over a Postgres warehouse using SQL.
- Tracked experiments and model versions in MLflow.

Junior Data Scientist, Indus Retail Analytics | Jul 2020 - Feb 2022
- Churn models in Python and scikit-learn; weekly SQL reporting.

EDUCATION
BS Computer Science, FAST NUCES, 2016 - 2020

SKILLS
Python, PyTorch, SQL, Docker, Kubernetes, Airflow, MLflow, Git
"""),
    "G02": ("J1", """Lucia Romero
lucia.romero@example.com | Toronto, Canada

Applied Scientist with five years of shipping models in regulated industries.

Work History
Applied Scientist - Granite Insurance (01/2021 - Present)
  Trained TensorFlow ranking models for claims triage.
  Containerised inference services and ran them on Amazon EKS.
  Wrote pipelines in Prefect; heavy use of BigQuery SQL.
Research Assistant - University of Waterloo (09/2019 - 12/2020)
  Neural text classification for clinical notes (NLP).

Education
MSc Computer Science, University of Waterloo

Tools: Python, TensorFlow, SQL, Prefect, Kubernetes (EKS), Docker
"""),
    "G03": ("J1", """Arjun Iyer | arjun.iyer@example.com | Austin, TX

SUMMARY
Data scientist who likes clean experiments and simple models.

PROFESSIONAL EXPERIENCE
Data Scientist, Redwood Analytics          Aug 2023 - Present
- Logistic regression and gradient boosting (scikit-learn, XGBoost) for marketing response.
- Wrote SQL against Snowflake; built feature tables by hand.
Data Analyst, Redwood Analytics            Jun 2021 - Jul 2023
- Excel and Tableau reporting for the sales team.

EDUCATION
BS Statistics, 2017 - 2021

SKILLS
Python, scikit-learn, XGBoost, SQL, statistics, Tableau
"""),
    "G04": ("J1", """Omar Siddiqui
omar.siddiqui@example.com | Islamabad

EXPERIENCE
Senior Software Engineer, Harbor Systems (Jan 2019 - Present)
- Python and Go microservices; Docker everywhere, Kubernetes on GKE.
- Owns the Postgres schema and SQL performance tuning.
Software Engineer, Orchid Telecom (Jul 2016 - Dec 2018)
- Java backend for billing.

PROJECTS
- Side project: fine-tuned a PyTorch image classifier for plant diseases.

SKILLS
Python, Go, Java, Docker, Kubernetes, SQL, PostgreSQL, Git
"""),
    "G05": ("J1", """Mei Chen
mei.chen@example.com | Lahore

Recent graduate looking for an entry-level ML role.

EDUCATION
BS Computer Science, LUMS, 2022 - 2026 (GPA 3.7)
Coursework: deep learning, NLP, computer vision

EXPERIENCE
Machine Learning Intern, Indus AI Labs | Jun 2025 - Nov 2025
- Trained PyTorch models for Urdu text classification.

SKILLS
Python, PyTorch, NumPy, pandas, Git
"""),
    "G06": ("J1", """Fatima Zaidi
fatima.zaidi@example.com | Lahore, Pakistan

EXPERIENCE
Senior Accountant, Crescent Textiles | Sep 2020 - Present
- Month-end close, IFRS reporting and audit support.
Accounts Officer, Baker and Co | Jan 2017 - Aug 2020
- Payroll and tax filings.

SKILLS
Excel, SAP, IFRS, payroll, Python (basic scripting for reconciliations)
"""),
    # ------------------------------------------------------------------ J2
    "G07": ("J2", """Ayesha Malik
ayesha.malik@example.com | Lahore

EXPERIENCE
Data Analyst, Northwind Retail | Feb 2023 - Present
- Built Power BI dashboards used by 12 category managers.
- Wrote SQL for weekly sales and margin analysis; advanced Excel models.
- Ran A/B tests on promotions with Python (pandas, scipy).
Junior Analyst, Northwind Retail | Aug 2021 - Jan 2023
- Excel reporting and data cleaning.

SKILLS
SQL, Excel, Power BI, Python, pandas, statistics, communication
"""),
    "G08": ("J2", """Liam Walsh - Business Intelligence Analyst
liam.walsh@example.com | Manchester, UK

EXPERIENCE
BI Analyst, Atlas Foods (2022 - present)
- T-SQL reporting on a SQL Server warehouse.
- Excel: pivot tables, Power Query, VBA.
- Looker dashboards for supply chain teams; presented monthly to directors.
Reporting Assistant, Atlas Foods (2020 - 2022)
- Maintained weekly Excel packs.

SKILLS: T-SQL, Excel, Looker, VBA, stakeholder presentations
"""),
    "G09": ("J2", """Zara Hussain
zara.hussain@example.com | Dubai, UAE

EXPERIENCE
Marketing Coordinator, Spark Media Group | Mar 2024 - Present
- Weekly campaign reports in Excel and Google Analytics.
- Coordinated with designers and sales on launch plans.
Marketing Assistant, Spark Media Group | Jan 2023 - Feb 2024

SKILLS
Excel, Google Analytics, Canva, communication
"""),
    "G10": ("J2", """Ethan Brooks
ethan.brooks@example.com | Austin, TX

EDUCATION
BS Economics, 2021 - 2025

EXPERIENCE
Analytics Intern, Summit Bank | May 2025 - Present
- Wrote SQL queries and Tableau dashboards for branch performance.
- Automated a monthly report with Python.

SKILLS
SQL, Tableau, Python, Excel
"""),
    "G11": ("J2", """Priya Mehta
priya.mehta@example.com | Toronto

Senior data scientist, 9 years across retail and banking.

EXPERIENCE
Senior Data Scientist, Meridian Retail Group | Apr 2019 - Present
- Pricing models, experiment design and A/B testing at scale.
- SQL, Python (pandas), Tableau executive dashboards.
Data Analyst, Summit Bank | Jan 2016 - Mar 2019
- Excel and SQL reporting for risk.
Junior Analyst, Summit Bank | Jun 2015 - Dec 2015

SKILLS
Python, pandas, SQL, Tableau, Excel, statistics, machine learning
"""),
    "G12": ("J2", """Grace Okafor
grace.okafor@example.com | Manchester

EXPERIENCE
Registered Nurse, City General Hospital | Oct 2020 - Present
- Acute medical ward; BLS and ACLS certified.
- Kept audit spreadsheets in Excel for the ward's falls data.

SKILLS
Patient care, medication administration, Excel
"""),
    # ------------------------------------------------------------------ J3
    "G13": ("J3", """Sara Raza ACCA
sara.raza@example.com | Lahore, Pakistan

EXPERIENCE
Accountant, Crescent Textiles | Jan 2021 - Present
- Month-end close and IFRS financial statements for a 900-person mill.
- Supported external audit; payroll and sales tax compliance.
- Cost accounting for three production lines in SAP.
Audit Associate, Baker and Co Chartered Accountants | Jul 2018 - Dec 2020
- Audit fieldwork for manufacturing clients.

QUALIFICATIONS
ACCA member since 2021

SKILLS
IFRS, SAP, payroll, taxation, audit, Excel, cost accounting
"""),
    "G14": ("J3", """Yusuf Haddad, Chartered Accountant (ICAP)
yusuf.haddad@example.com | Karachi

EXPERIENCE
Finance Manager, Granite Cement Ltd (2019 - Present)
- Prepared statutory financial statements under International Financial Reporting Standards.
- Ran the Oracle ERP general ledger and month-end close.
- Withholding tax returns and statutory audit liaison.
Audit Senior, Baker and Co (2015 - 2019)

SKILLS
Financial reporting, Oracle ERP, withholding tax, audit
"""),
    "G15": ("J3", """Nadia Khan
nadia.khan@example.com | Lahore

EXPERIENCE
Accounts Assistant, Atlas Foods | Mar 2024 - Present
- Payroll for 120 staff and bank reconciliations in QuickBooks.
- Prepared monthly sales tax workings in Excel.

EDUCATION
ACCA (part-qualified, 9 of 13 papers)

SKILLS
QuickBooks, payroll, Excel, reconciliation
"""),
    "G16": ("J3", """Oliver Martin
oliver.martin@example.com | London

EXPERIENCE
Audit Associate, Lindqvist & Partners LLP | Sep 2022 - Present
- External audits of manufacturing and retail clients under IFRS.
- Tested revenue, inventory and payroll controls.

EDUCATION
BSc Accounting and Finance, 2019 - 2022
ACA trainee (exams in progress)

SKILLS
IFRS, audit, Excel
"""),
    "G17": ("J3", """Kenji Tanaka
kenji.tanaka@example.com

Bookkeeper with long experience for small businesses.

EXPERIENCE
Freelance Bookkeeper - various clients
- Bookkeeping, invoicing and bank reconciliations in QuickBooks and Xero.
Office Bookkeeper - Lakeside School
- Fees ledger and supplier payments.

SKILLS
QuickBooks, Xero, bookkeeping, Excel
"""),
    "G18": ("J3", """Tunde Adeyemi
tunde.adeyemi@example.com | Nairobi

EXPERIENCE
Software Engineer, Harbor Systems | Jan 2020 - Present
- Built the billing module integrating with SAP for invoicing.
- Java, SQL and React.

SKILLS
Java, SQL, React, SAP integration
"""),
    # ------------------------------------------------------------------ J4
    "G19": ("J4", """Amara Nwosu RN
amara.nwosu@example.com | Manchester, UK

EXPERIENCE
Registered Nurse, Acute Medical Unit, Northgate Hospital | Feb 2022 - Present
- 30-bed acute medical ward; medication administration and patient education.
- Documentation in Epic electronic health records.
- Infection control link nurse for the ward.
Staff Nurse, Riverside Clinic | Sep 2020 - Jan 2022

CERTIFICATIONS
BLS, ACLS

SKILLS
Acute care, medication administration, patient education, EHR, wound care
"""),
    "G20": ("J4", """Mariam Hussain
mariam.hussain@example.com | Lahore, Pakistan

Registered with the Pakistan Nursing Council.

WORK EXPERIENCE
Staff Nurse - Medical Ward, Services Hospital Lahore (Jan 2023 - Present)
  Care for 25 acutely unwell adult patients per shift.
  Administering medicines and teaching patients about discharge plans.
  Electronic patient record entries for every shift.
Nurse Intern, Services Hospital Lahore (Jan 2022 - Dec 2022)

Certificates: Basic Life Support (2024)
"""),
    "G21": ("J4", """Chloe Bennett
chloe.bennett@example.com | Manchester

Newly qualified nurse.

EXPERIENCE
Registered Nurse, City General Hospital | Sep 2025 - Present
- Preceptorship on a surgical ward; medication administration.

EDUCATION
BSc Nursing, University of Salford, 2022 - 2025

CERTIFICATIONS
BLS
"""),
    "G22": ("J4", """Daniel Okafor
daniel.okafor@example.com | Manchester

EXPERIENCE
Healthcare Assistant, City General Hospital | Jan 2021 - Present
- Personal care, observations and vital signs on an acute medical ward.
- Infection control and hand hygiene audits.
Care Worker, Meadow View Care Home | Mar 2019 - Dec 2020

SKILLS
Patient care, vital signs, infection control
"""),
    "G23": ("J4", """Hina Raza
hina.raza@example.com | Islamabad

EXPERIENCE
Medical Receptionist, Meridian Health Clinic | Jun 2022 - Present
- Booked appointments and managed patient records in the clinic system.
- Front-desk triage of phone calls.

SKILLS
Scheduling, data entry, customer service, communication
"""),
    "G24": ("J4", """Bilal Ahmed
bilal.ahmed@example.com | Karachi

EXPERIENCE
Science Teacher, Lakeside School | Aug 2018 - Present
- Taught biology and first aid to grades 8-10.

CERTIFICATIONS
First Aid at Work

SKILLS
Lesson planning, classroom management, communication
"""),
    # ------------------------------------------------------------------ J5
    "G25": ("J5", """Nadia Siddiqui
nadia.siddiqui@example.com | Karachi, Pakistan

EXPERIENCE
HR Generalist, Swift Couriers | Apr 2022 - Present
- End-to-end recruitment for warehouse and office roles; onboarding for 300 hires a year.
- Employee relations cases and policy advice in line with labor law.
- Administered BambooHR (HRIS) and coordinated monthly payroll with finance.
HR Officer, Atlas Foods | Feb 2020 - Mar 2022
- Recruitment and onboarding.

SKILLS
Recruitment, onboarding, employee relations, labor law, HRIS, payroll
"""),
    "G26": ("J5", """Grace Lindqvist
grace.lindqvist@example.com | Dubai

People Partner with five years in fast-growing companies.

EXPERIENCE
People Partner, Orchid Telecom (Mar 2021 - Present)
- Talent acquisition for engineering and sales.
- Designed new-joiner induction.
- Grievance and disciplinary cases; UAE labour law compliance.
- Workday administration and payroll inputs.
People Coordinator, Blue Fern Studio (Jan 2020 - Feb 2021)

CIPD Level 5
"""),
    "G27": ("J5", """Ethan Martin
ethan.martin@example.com | Austin

EXPERIENCE
Recruiter, Summit Bank | Jun 2023 - Present
- Full-cycle recruitment for branch roles; onboarding coordination.
Recruitment Coordinator, Summit Bank | Jan 2022 - May 2023

SKILLS
Recruitment, onboarding, LinkedIn Recruiter, interviewing
"""),
    "G28": ("J5", """Fatima Iyer
fatima.iyer@example.com | Lahore

EXPERIENCE
Payroll Officer, Crescent Textiles | Jan 2021 - Present
- Monthly payroll for 900 staff; statutory deductions under labor law.
- Maintains employee records in the HRIS.
Payroll Assistant, Crescent Textiles | Jul 2019 - Dec 2020

SKILLS
Payroll, HRIS, Excel, labor law
"""),
    "G29": ("J5", """Omar Tanaka
omar.tanaka@example.com | Karachi

EXPERIENCE
Office Administrator, Harbor Systems | Mar 2024 - Present
- Scheduling, supplies and visitor management.
- Helped HR file new-hire paperwork.

SKILLS
Scheduling, data entry, Microsoft Office
"""),
    "G30": ("J5", """Priya Brooks
priya.brooks@example.com | Toronto

EXPERIENCE
Marketing Manager, Spark Media Group | Feb 2021 - Present
- Led a team of six; hired two marketers; ran campaign planning.
Marketing Specialist, Orchid Telecom | Jun 2018 - Jan 2021

SKILLS
Campaign management, SEO, content strategy, leadership
"""),
}
