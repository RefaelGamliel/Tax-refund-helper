# orchestrator/document_classifier.py
# Decides what kind of document an uploaded file is, from its extracted text.
import re

from form135_builder.support_parser import TYPES as SUPPORT, detect

FORM_106 = "form_106"
DONATION_RECEIPT = "donation_receipt"
PAYSLIP = "payslip"
ID_APPENDIX = "id_appendix"
UNKNOWN = "unknown"

LABELS_HE = {
    FORM_106: "טופס 106",
    DONATION_RECEIPT: "קבלה על תרומה",
    PAYSLIP: "תלוש שכר",
    ID_APPENDIX: "ספח ת.ז.",
    UNKNOWN: "לא מזוהה",
    **{key: t["he"] for key, t in SUPPORT.items()},
}
# a score that leaves no doubt; below it, a supporting document is looked for first
CERTAIN = {FORM_106: 4, DONATION_RECEIPT: 3, PAYSLIP: 3, ID_APPENDIX: 3}


def _score(text, patterns):
    return sum(1 for p in patterns if re.search(p, text))


def scores(text) -> dict:
    return {
        FORM_106: _score(text, [r"106", r"ניכויים", r"158", r"042", r"לשנת המס|שנת המס",
                                r"הכנסה חייבת|משכורת"]),
        DONATION_RECEIPT: 1.5 * _score(text, [r"סעיף\s*46|לסעיף\s*46", r"תרומה|תרומת|תרומות",
                                              r"קבלה", r"עמותה|מוסד ציבורי"]),
        # weighted: payslips also mention deductions, salary and the tax year
        PAYSLIP: 1.5 * _score(text, [r"תלוש", r"שכר יסוד|משכורת בסיס", r"נטו לתשלום|שכר נטו",
                               r"ימי עבודה|שעות"]),
        ID_APPENDIX: _score(text, [r"ספח", r"תעודת זהות", r"מרשם האוכלוסין", r"ילדים|ילד",
                                   r"מצב אישי", r"שם האם|לאום"]),
    }


def classify(pages) -> str:
    text = "\n".join(p.get("full_text") or "" for p in pages)
    scores_ = scores(text)
    best = max(scores_, key=scores_.get)
    if scores_[best] < CERTAIN[best] and not re.search(r"טופס\s*106(?!\d)", text):
        support = detect(text)
        if support:
            return support
    return best if scores_[best] >= 2 else UNKNOWN
