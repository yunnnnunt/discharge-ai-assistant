import fitz  # PyMuPDF
import docx
import qrcode
from fpdf import FPDF
import os
from google import genai
from google.genai import types

def _extract_text_from_image(image_path):
    """使用免費的 Google Gemini 視覺模型將圖片中的衛教文字辨識出來"""
    client = genai.Client()  # 會自動讀取環境變數 GEMINI_API_KEY
    with open(image_path, "rb") as f:
        image_bytes = f.read()

    ext = os.path.splitext(image_path)[1].lower().replace(".", "")
    mime_type = "image/jpeg" if ext in ["jpg", "jpeg"] else f"image/{ext}"

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[
            types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
            "請將這張出院衛教單張或藥袋圖片中的所有文字完整、準確地辨識並轉錄為純文字，保留原本的條列結構。"
        ]
    )
    return response.text.strip()

def extract_text_from_file(file_path):
    if not file_path:
        return ""
    ext = os.path.splitext(file_path)[1].lower()
    text = ""
    if ext == ".pdf":
        doc = fitz.open(file_path)
        for page in doc:
            text += page.get_text("text") + "\n"
    elif ext == ".docx":
        doc = docx.Document(file_path)
        for para in doc.paragraphs:
            text += para.text + "\n"
    elif ext == ".txt":
        with open(file_path, "r", encoding="utf-8") as f:
            text = f.read()
    elif ext in [".jpg", ".jpeg", ".png"]:
        text = _extract_text_from_image(file_path)
    else:
        raise ValueError("不支援的檔案格式，請上傳 PDF、Word (.docx)、TXT 或 JPG/PNG 圖片檔。")
    return text.strip()

def generate_qr_code(record_id, base_url="http://127.0.0.1:7860"):
    qr_data = f"{base_url}/?id={record_id} (照護代碼: {record_id})"
    qr = qrcode.QRCode(version=1, box_size=8, border=2)
    qr.add_data(qr_data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    qr_path = f"qr_{record_id}.png"
    img.save(qr_path)
    return qr_path

def generate_large_font_pdf(record_id, category, med, diet, wound, followup):
    pdf = FPDF()
    pdf.add_page()

    # 自動尋找專案目錄或 Windows 系統內建的繁體中文字型（避免找不到字型導致崩潰或亂碼）
    font_candidates = [
        "NotoSansTC-Regular.ttf",
        r"C:\Windows\Fonts\msjh.ttc",    # Windows 微軟正黑體
        r"C:\Windows\Fonts\msjhbd.ttc",  # Windows 微軟正黑體粗體
        r"C:\Windows\Fonts\kaiu.ttf",    # Windows 標楷體
    ]
    font_loaded = False
    for fp in font_candidates:
        if os.path.exists(fp):
            try:
                pdf.add_font("ZHFont", "", fp)
                pdf.set_font("ZHFont", size=18)
                font_loaded = True
                break
            except Exception:
                continue

    if not font_loaded:
        # 若真的完全找不到中文字型，請至少確保文字不會造成 fpdf2 崩潰
        raise FileNotFoundError("找不到繁體中文字型檔，請將 NotoSansTC-Regular.ttf 放入專案資料夾中。")

    # 標題（大字體設計，方便高齡患者閱讀）
    pdf.cell(0, 14, text=f"個人化返家照護指引 (代碼: {record_id})", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.set_font_size(14)
    pdf.cell(0, 10, text=f"照護類別：{category}", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(6)

    sections = [
        ("一、藥物注意事項", med),
        ("二、飲食及生活注意事項", diet),
        ("三、傷口照護方式", wound),
        ("四、返診及警示資訊", followup),
    ]

    for title, content in sections:
        pdf.set_font_size(16)
        pdf.cell(0, 12, text=title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font_size(14)  # 內文維持 14pt 大字體
        pdf.multi_cell(0, 9, text=str(content) if content else "無特別註記")
        pdf.ln(5)

    # 使用絕對路徑，確保 Gradio 在任何情況下都能正確提供下載
    output_path = os.path.abspath(f"Care_Guide_{record_id}.pdf")
    pdf.output(output_path)
    return output_path