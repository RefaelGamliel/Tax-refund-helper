# form135_builder/models.py
# Unified data model: every parser returns these structures, so mapping to
# Form 135 does not depend on which payroll company issued a document.
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional


@dataclass
class ExtractedField:
    key: str                 # internal key, e.g. "taxable_income"
    value: Decimal
    source_file: str
    source_label: str = ""   # the text found in the original document
    confidence: float = 1.0  # 0..1


@dataclass
class EmployerYear:
    """Data from one Form 106 (one employer, one tax year)."""
    source_file: str
    owner: str = "filer"          # whose employer: "filer" / "spouse"
    employer_name: str = ""
    employer_tax_file: str = ""   # תיק ניכויים
    employee_id: str = ""
    employee_first_name: str = ""
    employee_last_name: str = ""
    id_hints: list = field(default_factory=list)   # digits that may be the holder's ID, maybe partial
    tax_year: Optional[int] = None
    issuer: str = "generic"       # payroll vendor module that parsed it
    layout: str = ""              # recognized page layout (layouts_106), "" if unknown
    layout_he: str = ""
    fields: dict = field(default_factory=dict)   # key -> ExtractedField
    warnings: list = field(default_factory=list)

    def amount(self, key) -> Decimal:
        f = self.fields.get(key)
        return f.value if f else Decimal(0)


@dataclass
class DonationReceipt:
    source_file: str
    amount: Optional[Decimal] = None
    date: Optional[str] = None            # dd/mm/yyyy as printed
    tax_year: Optional[int] = None
    institution_name: str = ""
    name_source: str = ""                 # how the name was found: "registry" is the official name
    pages: list = field(default_factory=list)        # in a file that holds several receipts
    institution_number: str = ""
    section_46_mentioned: bool = False
    owner: str = "filer"                  # who donated: "filer" / "spouse"
    name_lines: list = field(default_factory=list)   # the receipt's text, to look for the donor's name in
    id_hints: list = field(default_factory=list)     # digits that may be the donor's ID
    confidence: float = 0.0
    warnings: list = field(default_factory=list)


@dataclass
class PersonalDetails:
    first_name: str = ""
    last_name: str = ""
    father_name: str = ""
    id_number: str = ""
    birth_date: str = ""
    address: str = ""              # for mail
    city: str = ""
    zip_code: str = ""
    home_address: str = ""         # only when different from the mail address
    home_zip_code: str = ""
    phone: str = ""                # mobile
    phone_other: str = ""
    occupation: str = ""
    employer_address: str = ""
    work_phone: str = ""
    email: str = ""
    marital_status: str = ""       # in the tax year
    sex: str = ""                  # "זכר" / "נקבה"
    bank_name: str = ""
    bank_branch: str = ""
    bank_account: str = ""
    spouse_first_name: str = ""
    spouse_last_name: str = ""
    spouse_id_number: str = ""
    spouse_birth_date: str = ""
    spouse_sex: str = ""
    spouse_father_name: str = ""
    spouse_occupation: str = ""
    spouse_employer_address: str = ""
    spouse_work_phone: str = ""
