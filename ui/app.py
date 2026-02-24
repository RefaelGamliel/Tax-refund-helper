import streamlit as st
import datetime

st.set_page_config(page_title="מחולל טופס 135", page_icon="page", layout="wide")
st.title("מערכת אוטומטית להכנת טופס 135")
st.markdown("----")

st.header("העלאת מסמכים")
st.info("אפשר להעלות גם ספח ת.ז., המערכת תדע לחלץ פרטים אישיים ופרטי בן זוג")

uploaded_files = st.file_uploader(
    "גרור לכאן טפסי 106, ספח ת.ז. ומסמכים נלווים אם צריך",
    accept_multiple_files=True, 
    type=["pdf", "jpg", "jpeg", "png"])

if uploaded_files:
    st.success(f"הועלו {len(uploaded_files)} קבצים בהצלחה!")
    for file in uploaded_files:
        st.write(f"שם הקובץ: {file.name}")

st.markdown("----")
st.header("פרטים עבור טופס 135 -(ניתנים לעריכה)")
st.write("וודא שהנתונים שנשאבו נתונים, אפשר לתקן כל שדה באופן ידני")

col1, col2 = st.columns(2)
with col1:
    st.text_input("שם פרטי", value="יוסי")
    st.text_input("שם משפחה", value="כהן")  
    st.text_input("מספר ת.ז.", value="123456789")
    st.date_input("תאריך לידה", value=datetime.date(1990, 1, 1))
    st.text_input("כתובת", value="רחוב הדוגמה 1, תל אביב")
    st.text_input("שם האב", value="משה כהן")

    marital_status = st.selectbox("מצב משפחתי", ["רווק", "נשוי", "גרוש", "אלמן"])
    
with col2:
    st.subheader("נתוני הכנסות וניכויים")
    st.write("הכנסה משכורת (סעיף 158/172)")
    total_income = st.number_input("סכום הכנסה", 
                                   value=50000, 
                                   step = 1000,
                                   help= "עבור קוד 158/172 בטופס 135")
    st.caption("פירוט חישוב: 100,000  (טופס 106-1 מטריקס) + 50,000 (טופס 106-2 אינטל)")

    st.write("מס שנוכה במקור (סעיף 042)")
    tax_paid = st.number_input("סכום מס שנוכה", 
                               value=15000, 
                                step = 100,
                                 help="פירוט חישוב: 10,000 (טופס 106-1 מטריקס) + 5,000 (טופס 106-2 אינטל)")
    
    st.markdown("----")

    st.header("אישור והפקה")
    col3,col4 = st.columns(2)
    with col3:
        submittion_date = st.date_input("תאריך הגשה", value=datetime.date.today())
    with col4:
        signature = st.text_input("חתימה דיגיטלית (הקלד את שמך)", value="יוסי כהן") 

    if st.button("הפק טופס 135",
                 type="primary",
                 use_container_width=True):
        if marital_status == "בחר/י מצב משפחתי" or salary_type == "בחר/י סוג הכנסה":
            st.error("אנא מלא את כל השדות הנדרשים לפני הפקת הטופס")
        elif not signature:
            st.error("אנא הזן חתימה דיגיטלית כדי להמשיך")
        else:
            st.success("מנפיק טופס")
