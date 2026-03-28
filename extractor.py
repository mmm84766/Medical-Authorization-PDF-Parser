import io
import json
import re
import os
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))


def extract_text_from_pdf(pdf_file) -> str:
    """Try pdfplumber -> pymupdf -> pypdf until one works."""
    # Read bytes once
    if hasattr(pdf_file, "read"):
        pdf_bytes = pdf_file.read()
    else:
        with open(pdf_file, "rb") as f:
            pdf_bytes = f.read()

    # Strategy 1: pdfplumber
    try:
        import pdfplumber
        pages = []
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages:
                t = page.extract_text()
                if t:
                    pages.append(t)
        text = "\n\n".join(pages).strip()
        if text:
            return text
    except Exception:
        pass

    # Strategy 2: pymupdf — handles fax/image-heavy PDFs better
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        pages = [page.get_text() for page in doc]
        text = "\n\n".join(pages).strip()
        if text:
            return text
    except Exception:
        pass

    # Strategy 3: pypdf
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages = [p.extract_text() or "" for p in reader.pages]
        text = "\n\n".join(pages).strip()
        if text:
            return text
    except Exception:
        pass

    # Strategy 4: OCR via pytesseract (scanned/image PDFs)
    try:
        from pdf2image import convert_from_bytes
        import pytesseract
        images = convert_from_bytes(pdf_bytes, dpi=300)
        pages = [pytesseract.image_to_string(img) for img in images]
        text = "\n\n".join(pages).strip()
        if text:
            return text
    except Exception:
        pass

    return ""


SYSTEM_PROMPT = """You are a medical authorization document parser.
Extract structured data from the provided text and return ONLY valid JSON.

Return this exact structure:
{
  "result": [
    {
      "From": "<sender organization>",
      "Member Name": "<full member name>",
      "Auth Status": "<auth status>",
      "Reference#": "<reference number>",
      "Service start date": "<MM/DD/YYYY>",
      "Service end date": "<MM/DD/YYYY>",
      "Insurance Name": "<insurance company full name>",
      "Service/Units Approved": [
        {
          "<CPT code>": "<units description>"
        }
      ]
    }
  ]
}

Rules:
- If a field is missing, use "N/A"
- For Service/Units Approved, each CPT code is a separate key in the object
- Return ONLY the JSON, no explanation or markdown
"""


def parse_with_llm(text: str) -> dict:
    """Send extracted text to Groq LLM and get structured JSON back."""
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Parse this authorization document:\n\n{text}"}
        ],
        temperature=0,
        response_format={"type": "json_object"}
    )
    raw = response.choices[0].message.content
    return json.loads(raw)


def fallback_regex_parse(text: str) -> dict:
    """Basic regex fallback if LLM is unavailable."""
    def find(pattern, default="N/A"):
        m = re.search(pattern, text, re.IGNORECASE)
        return m.group(1).strip() if m else default

    member = find(r"Member Name[:\s]+([A-Z ]+)")
    auth_status = find(r"Auth Status[:\s]+(\w+)")
    ref = find(r"(?:Reference#|Authorization #)[:\s]+([\d]+)")
    start = find(r"Service Start Date[:\s]+([\d/]+)")
    end = find(r"Service End Date[:\s]+([\d/]+)")
    insurance = find(r"(Molina Healthcare[^\n,]+)")
    sender = find(r"From[:\s]+([^\n]+)")

    cpt_pattern = re.findall(r"(9\d{4})[:\s\u2013-]+([^\n]+)", text)
    services = [{code: desc.strip()} for code, desc in cpt_pattern] if cpt_pattern else []

    return {
        "result": [{
            "From": sender,
            "Member Name": member.title(),
            "Auth Status": auth_status,
            "Reference#": ref,
            "Service start date": start,
            "Service end date": end,
            "Insurance Name": insurance,
            "Service/Units Approved": services
        }]
    }


def process_pdf(pdf_file) -> dict:
    """Full pipeline: extract text -> LLM parse -> return JSON."""
    text = extract_text_from_pdf(pdf_file)

    if not text.strip():
        return {"error": "Could not extract text from PDF. The file may be a scanned image — OCR support needed."}

    api_key = os.getenv("GROQ_API_KEY")
    if api_key:
        try:
            return parse_with_llm(text)
        except Exception as e:
            result = fallback_regex_parse(text)
            result["_warning"] = f"LLM failed, used regex fallback: {str(e)}"
            return result
    else:
        result = fallback_regex_parse(text)
        result["_warning"] = "No GROQ_API_KEY found, used regex fallback"
        return result
