import os

from app.core.security import hash_password
from app.db.database import SessionLocal
from app.db.models import College, Scholarship, User


def seed_data() -> None:
    db = SessionLocal()

    admin_email = os.getenv("SEED_ADMIN_EMAIL")
    admin_password = os.getenv("SEED_ADMIN_PASSWORD")
    if bool(admin_email) != bool(admin_password):
        raise ValueError("Set both SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD, or neither")
    if admin_email and admin_password and not db.query(User).filter(User.email == admin_email).first():
        db.add(
            User(
                email=admin_email,
                full_name="System Administrator",
                hashed_password=hash_password(admin_password),
                is_superuser=True,
            )
        )
        db.commit()
        print(f"Admin user seeded ({admin_email})")

    # Skip if already seeded
    if db.query(Scholarship).first():
        print("ℹ️  Scholarships already present — skipping seed.")
        db.close()
        return

    # Colleges
    colleges = [
        College(
            name="Bhagwan Mahavir Polytechnic",
            state="Gujarat",
            city="Surat",
            courses_offered="Diploma in Computer Engineering, IT, Civil, Mechanical",
            is_recognized=True,
            website="https://bmpolytechnic.edu.in",
        ),
        College(
            name="Sardar Vallabhbhai National Institute of Technology (SVNIT)",
            state="Gujarat",
            city="Surat",
            courses_offered="B.Tech, M.Tech, PhD",
            is_recognized=True,
            website="https://www.svnit.ac.in",
            entrance_exams="JEE Main via JoSAA/CSAB",
            lateral_entry=False,
            eligibility_notes="10+2 with Physics, Chemistry, Maths; no diploma lateral entry into NITs.",
            admission_url="https://josaa.nic.in",
        ),
        College(
            name="Government Polytechnic, Ahmedabad",
            state="Gujarat",
            city="Ahmedabad",
            courses_offered="Diploma in CE, IT, EE, ME, Civil",
            is_recognized=True,
            website="https://gpahmedabad.ac.in",
            entrance_exams="Class 10 merit via ACPDC Gujarat",
            lateral_entry=False,
            eligibility_notes="Diploma admission after Class 10; its graduates enter degree 2nd year via ACPC D2D lateral entry.",
        ),
        College(
            name="IIT Bombay",
            state="Maharashtra",
            city="Mumbai",
            courses_offered="B.Tech, M.Tech, MSc, PhD",
            is_recognized=True,
            website="https://www.iitb.ac.in",
            entrance_exams="JEE Advanced via JoSAA",
            lateral_entry=False,
            eligibility_notes="10+2 with PCM + JEE Main cutoff; no diploma lateral entry into IITs.",
            admission_url="https://josaa.nic.in",
        ),
        College(
            name="NIT Surathkal",
            state="Karnataka",
            city="Mangalore",
            courses_offered="B.Tech, M.Tech, MCA, PhD",
            is_recognized=True,
            website="https://www.nitk.ac.in",
            entrance_exams="JEE Main via JoSAA/CSAB",
            lateral_entry=False,
            eligibility_notes="10+2 with PCM; no diploma lateral entry into NITs.",
            admission_url="https://josaa.nic.in",
        ),
        College(
            name="L.D. College of Engineering",
            state="Gujarat",
            city="Ahmedabad",
            courses_offered="B.Tech, M.Tech",
            is_recognized=True,
            website="https://www.ldce.ac.in",
            entrance_exams="GUJCET + boards via ACPC; D2D lateral via ACPC",
            lateral_entry=True,
            eligibility_notes="Diploma holders enter B.Tech 2nd year through ACPC Diploma-to-Degree counselling.",
            admission_url="https://acpc.in",
        ),
    ]
    db.add_all(colleges)
    db.flush()

    # Scholarships
    scholarships = [
        # All India — multiple categories
        Scholarship(
            title="Post Matric Scholarship for SC Students",
            provider="National Scholarship Portal (NSP)",
            description="Financial support for SC category students studying at post-matriculation or post-secondary stage across India.",
            state="All India",
            education_level="Diploma",
            min_marks_percent=50.0,
            max_family_income=250000,
            category="SC",
            pwd_only=False,
            amount="Full Tuition Fee + Maintenance Allowance",
            deadline="2026-10-31",
            apply_link="https://scholarships.gov.in",
            is_active=True,
        ),
        Scholarship(
            title="Post Matric Scholarship for ST Students",
            provider="Ministry of Tribal Affairs",
            description="Scholarship for ST students pursuing post-matric education including diploma and degree courses.",
            state="All India",
            education_level="Diploma",
            min_marks_percent=45.0,
            max_family_income=250000,
            category="ST",
            pwd_only=False,
            amount="Full Tuition + ₹1,200/month Maintenance",
            deadline="2026-11-30",
            apply_link="https://scholarships.gov.in",
            is_active=True,
        ),
        Scholarship(
            title="Post Matric Scholarship for OBC Students",
            provider="Ministry of Social Justice",
            description="Financial assistance for OBC students in post-matric courses. Covers tuition and maintenance.",
            state="All India",
            education_level="Diploma",
            min_marks_percent=50.0,
            max_family_income=300000,
            category="OBC",
            pwd_only=False,
            amount="Tuition Fee (non-refundable) + ₹750/month",
            deadline="2026-10-31",
            apply_link="https://scholarships.gov.in",
            is_active=True,
        ),
        Scholarship(
            title="AICTE Pragati Scholarship Scheme for Girls",
            provider="AICTE",
            description="Empowering female students pursuing Technical Diploma or Degree courses in AICTE-approved institutions.",
            state="All India",
            education_level="Diploma",
            min_marks_percent=60.0,
            max_family_income=800000,
            category="All",
            pwd_only=False,
            gender_eligibility="female",
            amount="₹50,000 / year",
            deadline="2026-12-31",
            apply_link="https://www.aicte-india.org/schemes/students-development-schemes/PRAGATI",
            is_active=True,
        ),
        Scholarship(
            title="AICTE Saksham Scholarship for PWD Students",
            provider="AICTE",
            description="Special scholarship for differently-abled students pursuing technical education.",
            state="All India",
            education_level="Diploma",
            min_marks_percent=50.0,
            max_family_income=800000,
            category="All",
            pwd_only=True,
            amount="₹50,000 / year",
            deadline="2026-12-31",
            apply_link="https://www.aicte-india.org/schemes/students-development-schemes/SAKSHAM",
            is_active=True,
        ),
        Scholarship(
            title="Central Sector Scheme of Scholarships for College Students",
            provider="MHRD",
            description="Merit-cum-means scholarship for students who scored above 80th percentile in Class 12 board exams.",
            state="All India",
            education_level="UG",
            min_marks_percent=80.0,
            max_family_income=800000,
            category="All",
            pwd_only=False,
            amount="₹20,000/year (UG) | ₹10,000/year for first 3 years",
            deadline="2026-11-30",
            apply_link="https://scholarships.gov.in",
            is_active=True,
        ),
        Scholarship(
            title="Prime Minister's Scholarship Scheme for Central Armed Police Forces",
            provider="Ministry of Home Affairs",
            description="For wards and widows of CAPF/Assam Rifles personnel. Covers professional degree courses.",
            state="All India",
            education_level="UG",
            min_marks_percent=60.0,
            max_family_income=None,
            category="All",
            pwd_only=False,
            amount="₹3,000/month (Boys) | ₹3,600/month (Girls)",
            deadline="2026-10-15",
            apply_link="https://scholarships.gov.in",
            is_active=True,
        ),
        Scholarship(
            title="INSPIRE Scholarship for Higher Education (SHE)",
            provider="Department of Science & Technology",
            description="For students in the top 1% of Class 12 boards pursuing BSc/BS/Integrated MS courses in natural & basic sciences.",
            state="All India",
            education_level="UG",
            min_marks_percent=85.0,
            max_family_income=None,
            category="All",
            pwd_only=False,
            amount="₹80,000 / year",
            deadline="2026-10-31",
            apply_link="https://online-inspire.gov.in",
            is_active=True,
        ),

        # Gujarat state-specific
        Scholarship(
            title="Digital Gujarat Post-Matric Scholarship",
            provider="Government of Gujarat",
            description="State scholarship scheme for domiciled students in Gujarat pursuing higher education.",
            state="Gujarat",
            education_level="Diploma",
            min_marks_percent=50.0,
            max_family_income=600000,
            category="OBC",
            pwd_only=False,
            amount="₹15,000 / year",
            deadline="2026-11-15",
            apply_link="https://www.digitalgujarat.gov.in",
            is_active=True,
        ),
        Scholarship(
            title="Mukhyamantri Yuva Swavalamban Yojana (MYSY)",
            provider="Government of Gujarat",
            description="Merit-based scholarship for Gujarat students scoring 80+ percentile in GUJCET/Board exams for diploma and degree courses.",
            state="Gujarat",
            education_level="Diploma",
            min_marks_percent=80.0,
            max_family_income=600000,
            category="All",
            pwd_only=False,
            amount="Up to ₹2,00,000 (total over course duration)",
            deadline="2026-09-30",
            apply_link="https://mysy.guj.nic.in",
            is_active=True,
        ),
        Scholarship(
            title="Gujarat SC Post-Matric Scholarship",
            provider="Director of Scheduled Caste Welfare, Gujarat",
            description="State-level scholarship for SC students from Gujarat pursuing post-matric education.",
            state="Gujarat",
            education_level="Diploma",
            min_marks_percent=40.0,
            max_family_income=250000,
            category="SC",
            pwd_only=False,
            amount="Full Tuition + Maintenance Allowance",
            deadline="2026-10-15",
            apply_link="https://www.digitalgujarat.gov.in",
            is_active=True,
        ),

        # Maharashtra
        Scholarship(
            title="Maharashtra Post-Matric Tuition Fee & Exam Fee for OBC Students",
            provider="Government of Maharashtra",
            description="Covers tuition and exam fees for OBC students domiciled in Maharashtra.",
            state="Maharashtra",
            education_level="UG",
            min_marks_percent=50.0,
            max_family_income=800000,
            category="OBC",
            pwd_only=False,
            amount="Full Tuition & Exam Fees",
            deadline="2027-01-31",
            apply_link="https://mahadbt.maharashtra.gov.in",
            is_active=True,
        ),

        # Karnataka
        Scholarship(
            title="Karnataka Post-Matric Scholarship for SC/ST Students",
            provider="Government of Karnataka",
            description="For SC/ST students from Karnataka pursuing post-matric courses.",
            state="Karnataka",
            education_level="UG",
            min_marks_percent=45.0,
            max_family_income=250000,
            category="SC/ST",
            pwd_only=False,
            amount="Full Tuition + Hostel Allowance",
            deadline="2026-12-31",
            apply_link="https://sw.kar.nic.in",
            is_active=True,
        ),

        # PG level
        Scholarship(
            title="UGC NET Junior Research Fellowship (JRF)",
            provider="University Grants Commission",
            description="Fellowship for UGC NET-JRF qualified candidates pursuing PhD/MPhil research.",
            state="All India",
            education_level="PG",
            min_marks_percent=55.0,
            max_family_income=None,
            category="All",
            pwd_only=False,
            amount="₹31,000/month (first 2 years) | ₹35,000/month (3rd year onwards)",
            deadline="2026-09-30",
            apply_link="https://ugcnet.nta.ac.in",
            is_active=True,
        ),

        # Inactive — archival record
        Scholarship(
            title="Discontinued Legacy Scheme 2020",
            provider="Old Ministry Programme",
            description="This scheme has been discontinued and is kept for archival purposes.",
            state="All India",
            education_level="UG",
            min_marks_percent=50.0,
            max_family_income=200000,
            category="All",
            pwd_only=False,
            amount="₹5,000 / year",
            deadline="2020-03-31",
            is_active=False,
        ),
    ]

    # Link first Gujarat Diploma scholarship to Bhagwan Mahavir Polytechnic
    for s in scholarships:
        if s.state == "Gujarat" and s.education_level == "Diploma" and colleges[0].id:
            s.college_id = colleges[0].id
            break

    db.add_all(scholarships)
    db.commit()
    db.close()
    print(f"✅ Seeded {len(colleges)} colleges and {len(scholarships)} scholarships!")


if __name__ == "__main__":
    seed_data()
