import os
import gradio as gr
from database import init_db, save_draft_record, approve_and_update_record, get_approved_record, _to_text
from doc_utils import extract_text_from_file, generate_qr_code, generate_large_font_pdf
from ai_engine import analyze_discharge_doc, rag_qa_answer

# 初始化資料庫
init_db()

# --- 事件處理函式 ---
def step1_analyze(file_obj, raw_text_input, category, extra_needs):
    extracted_text = ""
    if file_obj is not None:
        extracted_text = extract_text_from_file(file_obj.name)
    elif raw_text_input.strip():
        extracted_text = raw_text_input.strip()
    else:
        raise gr.Error("請上傳 PDF/Word/TXT/JPG/PNG 檔案，或直接貼上衛教文字！")

    parsed = analyze_discharge_doc(extracted_text, category, extra_needs)
    record_id = save_draft_record(category, extra_needs, extracted_text, parsed)

    # 確保顯示在頁面二文字框中的內容一定是乾淨的純文字
    return (
        record_id,
        _to_text(parsed.get("medications", "")),
        _to_text(parsed.get("diet_lifestyle", "")),
        _to_text(parsed.get("wound_care", "")),
        _to_text(parsed.get("followup_warnings", "")),
        f"✅ AI 分析完成！草稿編號：{record_id}。請切換至「頁面二」進行醫護審核與發布。"
    )

def step2_approve_and_publish(record_id, med, diet, wound, followup, request: gr.Request):
    if not record_id:
        raise gr.Error("找不到草稿編號，請先在頁面一執行 AI 分析。")
    approve_and_update_record(record_id, med, diet, wound, followup)
    
    # 安全地取得目前的公開網址 (gradio.live)
    current_base_url = "http://127.0.0.1:7860"
    if request and hasattr(request, "headers"):
        host = request.headers.get("host", "")
        if "gradio.live" in host:
            current_base_url = f"https://{host}"
        elif host:
            current_base_url = f"http://{host}"
            
    qr_path = generate_qr_code(record_id, base_url=current_base_url)

    # 順便幫頁面三產生好照護指引與大字體 PDF，實現網頁版自動帶入
    summary_md, pdf_btn = step3_load_patient_guide(record_id)
    
    return (
        qr_path,
        f"🎉 醫囑已核准發布！已自動將代碼【{record_id}】與指引同步至頁面三，亦可掃描右側 QR Code 開啟。",
        record_id,   # 自動填入頁面三的 patient_code_input
        summary_md,  # 自動填入頁面三的 guide_display
        pdf_btn      # 自動更新頁面三的下載按鈕
    )

def step3_load_patient_guide(record_id):
    if not record_id or not str(record_id).strip():
        return "請先輸入照護代碼並點擊「載入我的照護指引」。", gr.DownloadButton(visible=False)
    row = get_approved_record(record_id)
    if not row:
        return "⚠️ 查無此代碼或該份衛教資料尚未經醫護人員核准發布。", gr.DownloadButton(visible=False)
    
    # 生成大字體 PDF 供下載
    pdf_path = generate_large_font_pdf(
        row[0], row[1], row[4], row[5], row[6], row[7]
    )
    file_name = os.path.basename(pdf_path)

    summary_md = f"""
    ### 📋 個人化返家照護指引（照護類別：{row[1]}）
- **💊 藥物注意事項**：\n{row[4]}
- **🥗 飲食及生活注意事項**：\n{row[5]}
- **🩹 傷口照護方式**：\n{row[6]}
- **🏥 返診及警示資訊**：\n{row[7]}
    """
    return summary_md, gr.DownloadButton(
        label=f"📥 點此下載：{file_name}",
        value=pdf_path,
        variant="primary",
        visible=True
    )

def auto_load_from_url(request: gr.Request):
    code = ""
    print("====== 手機掃碼偵測 ======")
    if request:
        print("完整網址:", getattr(request, "url", "無"))
        print("query_params:", getattr(request, "query_params", "無"))
        if hasattr(request, "query_params") and "id" in request.query_params:
            code = request.query_params["id"].strip().upper()
        elif hasattr(request, "url") and "id=" in str(request.url):
            try:
                from urllib.parse import parse_qs, urlparse
                qs = parse_qs(urlparse(str(request.url)).query)
                if "id" in qs and qs["id"]:
                    code = qs["id"][0].strip().upper()
            except Exception as e:
                print("解析錯誤:", e)

    print("抓到的代碼:", code)
    if code:
        # 保險起見，去除可能多餘的空白或文字，只取純淨的 8 碼代碼
        code = code.split()[0].strip().upper()
        summary_md, pdf_btn = step3_load_patient_guide(code)
        print("代碼已載入:", code)
        return gr.update(selected="tab_patient"), code, summary_md, pdf_btn

    return gr.update(), "", "請先輸入照護代碼並點擊「載入我的照護指引」。", gr.DownloadButton(visible=False)

def step3_ask_question(record_id, question, chat_history):
    if not record_id:
        raise gr.Error("請先輸入您的照護代碼並載入指引。")
    if not question.strip():
        return chat_history, ""
    row = get_approved_record(record_id)
    if not row:
        raise gr.Error("無效的照護代碼。")

    if chat_history is None:
        chat_history = []

    answer, sources = rag_qa_answer(question, row)
    full_reply = f"{answer}\n\n---\n📚 **資料來源**：{sources}"

    # 配合 Gradio 6.0 的 Chatbot 格式（使用 role / content 字典）
    chat_history.append({"role": "user", "content": question})
    chat_history.append({"role": "assistant", "content": full_reply})
    return chat_history, ""

# --- Gradio 介面建構 ---
with gr.Blocks(title="AI 出院衛教與照護指引生成助手", theme=gr.themes.Soft()) as demo:
    gr.Markdown("# 🏥 AI 出院衛教與照護指引生成助手")
    gr.Markdown("解決出院醫病資訊落差：將專業醫囑轉譯為白話文，經醫護審核後提供病患個人化照護指引與 RAG 互動問答。")

    current_record_id = gr.State("")

    with gr.Tabs() as tabs:
        # ==========================================
        # 頁面一：出院資料上傳（醫護人員端）
        # ==========================================
        with gr.Tab("📄 頁面一：出院資料上傳 (醫護端)", id="tab_upload"):
            gr.Markdown("### 步驟 1：上傳衛教文件並設定病人照護條件")
            with gr.Row():
                with gr.Column():
                    file_input = gr.File(
                        label="上傳出院衛教文件 (支援 PDF, DOCX, TXT, JPG, PNG)",
                        file_types=[".pdf", ".docx", ".txt", ".jpg", ".jpeg", ".png"]
                    )
                    text_input = gr.Textbox(label="或直接貼上出院醫囑文字", lines=5, placeholder="若無檔案，可直接在此貼上出院病歷摘要或衛教文字...")
                with gr.Column():
                    category_input = gr.Dropdown(
                        label="選擇病人照護類別",
                        choices=["一般外科手術後", "骨科關節置換/骨折", "心血管疾病照護", "糖尿病與慢性病管理", "高齡多重用藥照護", "其他一般內科"],
                        value="一般外科手術後"
                    )
                    extra_needs_input = gr.Textbox(
                        label="輸入額外照護需求",
                        lines=3,
                        placeholder="例如：獨居長者需大字體與白話提醒、有服用抗凝血劑、對海鮮過敏..."
                    )
                    analyze_btn = gr.Button("🚀 開始 AI 分析", variant="primary")
                    step1_status = gr.Textbox(label="執行狀態", interactive=False)

        # ==========================================
        # 頁面二：AI 衛教內容整理（醫護人員審核與發布）
        # ==========================================
        with gr.Tab("🩺 頁面二：AI 衛教內容整理與審核 (醫護端)", id="tab_review"):
            gr.Markdown("### 步驟 2：檢視 AI 轉譯之白話內容，確認或修改後核准發布")
            with gr.Row():
                med_box = gr.Textbox(label="💊 藥物注意事項", lines=6)
                diet_box = gr.Textbox(label="🥗 飲食及生活注意事項", lines=6)
            with gr.Row():
                wound_box = gr.Textbox(label="🩹 傷口照護方式", lines=6)
                followup_box = gr.Textbox(label="🏥 返診及警示資訊", lines=6)

            with gr.Row():
                with gr.Column(scale=2):
                    approve_btn = gr.Button("✅ 醫護人員確認無誤，核准發布並產生 QR Code", variant="primary")
                    approve_status = gr.Textbox(label="發布狀態", interactive=False)
                with gr.Column(scale=1):
                    qr_image = gr.Image(label="病人專屬照護 QR Code", type="filepath", height=200)

        # ==========================================
        # 頁面三：AI 衛教問答與下載（病人／家屬端）
        # ==========================================
        with gr.Tab("💬 頁面三：個人化照護與 AI 衛教問答 (病人/家屬端)", id="tab_patient"):
            gr.Markdown("### 步驟 3：查看核准照護指引、下載大字體 PDF 或進行互動問答")
            with gr.Row():
                patient_code_input = gr.Textbox(label="請輸入專屬照護代碼 (掃描 QR Code 自動帶入)", placeholder="例如：A1B2C3D4")
                load_guide_btn = gr.Button("🔍 載入我的照護指引", variant="primary")

            with gr.Row():
                with gr.Column(scale=1):
                    guide_display = gr.Markdown("請先輸入照護代碼並點擊「載入我的照護指引」。")
                    pdf_download = gr.DownloadButton(label="📥 下載個人化大字體照護指引 (PDF)", visible=False)
                with gr.Column(scale=1):
                    chatbot = gr.Chatbot(label="AI 衛教互動問答 (嚴格依據核准醫囑回答)", height=400)
                    msg_input = gr.Textbox(label="輸入您的照護問題", placeholder="例如：傷口照護時要用到哪些藥材？什麼情況要立刻回診？")
                    send_btn = gr.Button("送出提問")

    # 綁定按鈕事件
    analyze_btn.click(
        fn=step1_analyze,
        inputs=[file_input, text_input, category_input, extra_needs_input],
        outputs=[current_record_id, med_box, diet_box, wound_box, followup_box, step1_status]
    )

    approve_btn.click(
        fn=step2_approve_and_publish,
        inputs=[current_record_id, med_box, diet_box, wound_box, followup_box],
        outputs=[qr_image, approve_status, patient_code_input, guide_display, pdf_download]
    )

    load_guide_btn.click(
        fn=step3_load_patient_guide,
        inputs=[patient_code_input],
        outputs=[guide_display, pdf_download]
    )

    send_btn.click(
        fn=step3_ask_question,
        inputs=[patient_code_input, msg_input, chatbot],
        outputs=[chatbot, msg_input]
    )

    # 網頁載入時自動檢查網址有沒有 ?id=代碼
    demo.load(
        fn=auto_load_from_url,
        inputs=None,
        outputs=[tabs, patient_code_input, guide_display, pdf_download]
    )

if __name__ == "__main__":
    demo.launch()