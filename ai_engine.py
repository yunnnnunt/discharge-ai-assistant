import json
from google import genai
from google.genai import types

# 會自動讀取環境變數 GEMINI_API_KEY
client = genai.Client()

def analyze_discharge_doc(raw_text, category, extra_needs):
    prompt = f"""
    你是一位專業且富有同理心的臨床衛教護理師。請將醫護人員上傳的出院衛教資料，
    轉譯為「高齡患者與家屬都能輕鬆看懂的白話文日常語言」（避免艱澀醫學縮寫，必要時加註白話解釋）。
    並依據病人的「照護類別」與「額外照護需求」，客製化整理出以下四個項目的 JSON 結構：
    - medications: 藥物注意事項（必須是「單一純文字字串」，可用換行與項目符號排版；若文件中無藥物資訊請填「無特別藥物註記」）
    - diet_lifestyle: 飲食及生活注意事項（必須是「單一純文字字串」，不可回傳字典或陣列）
    - wound_care: 傷口照護方式（必須是「單一純文字字串」，不可回傳字典或陣列）
    - followup_warnings: 返診及警示資訊（必須是「單一純文字字串」，不可回傳字典或陣列）

    【重要規定】：四個欄位的值都必須是直接給病人閱讀的「純文字字串 (string)」，絕對不要包含任何 JSON 括號 {{}} 或 []。

    【病人照護類別】：{category}
    【額外照護需求】：{extra_needs if extra_needs else '無'}
    【原始出院衛教文件】：
    {raw_text}
    """

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.3
        )
    )
    return json.loads(response.text)

def rag_qa_answer(question, approved_record_row):
    """直接將核准衛教資料交給 Gemini 2.5 Flash 進行檢索與嚴格範圍作答（避免 embedding 模型報錯）"""
    context_str = f"""
【核准指引 - 藥物注意事項】
{approved_record_row[4]}

【核准指引 - 飲食及生活注意事項】
{approved_record_row[5]}

【核准指引 - 傷口照護方式】
{approved_record_row[6]}

【核准指引 - 返診及警示資訊】
{approved_record_row[7]}

【醫院原始出院衛教單張】
{approved_record_row[3][:2500]}
"""

    prompt = f"""
你是「AI 出院衛教照護助手」。請【嚴格根據】下方提供的「核准衛教資料」用白話、溫暖的語氣回答病人或家屬的問題。
規定：
1. 絕對不可自行編造醫療建議或超出提供資料的範圍。
2. 如果資料中沒有提到該問題的答案，請明確回答：「目前核准的出院衛教資料中未包含此項資訊，建議您直接聯繫原主治醫療團隊或回診時詢問醫師。」
3. 請回傳 JSON 格式，包含兩個欄位：
   - answer: 給病人看的白話文回答（純文字字串）
   - sources: 回答所依據的資料來源標題（例如：【核准指引 - 傷口照護方式】）

核准衛教資料：
{context_str}

病人／家屬提問：{question}
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1
        )
    )
    result = json.loads(response.text)
    answer = result.get("answer", "無法產生回答，請稍後再試。")
    sources = result.get("sources", "核准出院衛教資料")
    return answer, sources