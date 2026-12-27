# תבניות טופס 135

**קיים:** 2019 עד 2025 (`form135_<year>.pdf` + `layout_<year>.json`). לשנים אחרות נבחרת התבנית הקרובה, והשנה המודפסת מוחלפת.
קובץ layout עם `"base": <year>` מכיל רק את מה ששונה מהטופס של אותה שנה, ו-`null` מוחק שדה שכבר לא קיים. `children_columns` הן עמודות הגיל של הילדים בטופס.
הטפסים הרשמיים של כל השנים: https://www.gov.il/he/service/itc135
קודי הסכומים מאותרים אוטומטית לפי התוויות המודפסות בטופס, ולכן תבנית של שנה אחרת צריכה רק קובץ layout. הטפסים משתנים בין השנים (עמודות גיל, תיבות סימון, טבלת המעסיקים), וצריך להשוות כל טופס חדש לקודם.

---


כאן שמים את הטופס הרשמי הריק של כל שנה:

- `form135_<year>.pdf` — הטופס הריק מאתר רשות המסים.
- `fields_<year>.json` — מיפוי בין השדות שלנו לשמות השדות בטופס, למשל:

```json
{
  "personal.first_name": "<field name in the PDF>",
  "personal.id_number": "<field name in the PDF>",
  "code.158": "<field name in the PDF>",
  "code.042": "<field name in the PDF>"
}
```

לקבלת רשימת שמות השדות בטופס:

```bash
python -c "from form135_builder.final_report_builder import list_template_fields as f; print('\n'.join(f('form135_builder/templates/form135_2024.pdf')))"
```

כשאין תבנית לשנה מסוימת, הכלי מפיק דף ריכוז נתונים במקום הטופס הרשמי.
