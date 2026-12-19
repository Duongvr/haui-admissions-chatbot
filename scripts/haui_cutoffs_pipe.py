"""
title: HaUI - Tra cứu điểm chuẩn
version: 1.1.1
requirements: psycopg2-binary, httpx
"""

import asyncio
from contextlib import closing
from decimal import Decimal
import json
import logging
import re
import unicodedata

import httpx
import psycopg2
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field


log = logging.getLogger(__name__)
# Tiền tố nhận biết câu hỏi bổ sung do Pipe gửi để nối tiếp lượt tra điểm.
CLARIFY = "Để tra cứu điểm tuyển sinh, "
# Các cụm từ giúp nhận diện câu hỏi cần tra điểm trong PostgreSQL.
POINT_TOPIC = re.compile(
    r"\b(?:diem chuan|diem san|diem trung tuyen|diem du dieu kien|"
    r"nguong dau vao|nguong dam bao chat luong dau vao|lay bao nhieu(?: diem)?|bao nhieu diem)\b"
)
YEAR = re.compile(r"\b20\d{2}\b")
PROGRAM_CODE = re.compile(r"\b\d{7,8}(?:[a-z][a-z0-9]*)?\b")
METHOD_CODE = re.compile(r"\b(?:phuong thuc\s*|pt\s*)(\d{1,2})\b")
SUBJECT_GROUP = re.compile(r"\b(?!pt)(?:[a-z]\d{2}|[a-z]{2}\d{1,2})\b")
ROUND = re.compile(r"\bdot (?:chinh|bo sung(?: \d+)?|\d+)\b")
DOCUMENT_TOPIC = re.compile(r"\b(?:ho so|giay to|quy che|hoc phi|han nop|cach dang ky)\b")
PROGRAM_QUERY_FILLER = re.compile(
    r"\b(?:dai hoc cong nghiep ha noi|thi tot nghiep thpt|thi thpt|danh gia nang luc|"
    r"danh gia tu duy|xet tuyen ket hop|chuyen nganh|chuong trinh|"
    r"toi muon biet|cho (?:toi|minh) hoi|la bao nhieu|bao nhieu|"
    r"haui|ha ui|nganh|nam|theo|diem|cua|to hop|hoc ba|hsa|tsa|dgnl|dgtd|a)\b"
)
PROGRAM_ALIASES = {"ktpm": "7480103", "cntt": "7480201"}
# Tên phương thức gắn với cả năm và mã vì cách gọi có thể khác nhau theo năm.
METHOD_NAMES = {
    (2023, "PT3"): "xét điểm thi tốt nghiệp THPT",
    (2024, "PT3"): "xét điểm thi tốt nghiệp THPT",
    (2025, "PT3"): "xét điểm thi tốt nghiệp THPT",
    (2026, "PT3"): "xét điểm thi tốt nghiệp THPT",
    (2025, "PT4"): "xét điểm đánh giá năng lực HSA",
    (2026, "PT4"): "xét điểm đánh giá năng lực HSA",
    (2025, "PT5"): "xét điểm đánh giá tư duy TSA",
    (2026, "PT5"): "xét điểm đánh giá tư duy TSA",
}
KIND_NAMES = {
    "FINAL": "Điểm chuẩn",
    "ENTRY_THRESHOLD": "Điểm sàn",
    "EARLY_ELIGIBILITY": "Điểm đủ điều kiện xét tuyển sớm",
}
ROUND_NAMES = {"MAIN": "đợt chính"}
SCORE_NAMES = {"HSA_RAW": "điểm HSA gốc", "TSA_RAW": "điểm TSA gốc"}
DOCUMENT_SCOPE = re.compile(r"\b(?:thac si|tien si|quoc te|dao tao tu xa|lien thong|chinh quy)\b")
FILE_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.I)
CREDIT_FEE = re.compile(
    r"(?im)^(?:[#*\s-]*(?:[IVXLCDM\d]+\.\s*)?)"
    r"(?:mức\s+)?học phí\s*:\s*(\d+(?:[.,]\d{3})*)\s*(?:đồng|VNĐ|VND)\s*/\s*tín chỉ"
)
# Hướng dẫn model trả lời tiếng Việt dựa trên các đoạn tài liệu được trích.
RAG_SYSTEM_PROMPT = (
    "Bạn là trợ lý tuyển sinh của Đại học Công nghiệp Hà Nội (HaUI). "
    "Trả lời bằng tiếng Việt, ngắn gọn, không lặp ý. "
    "Chỉ lấy thông tin tuyển sinh từ các trích đoạn đánh số được cung cấp. "
    "Xem các trích đoạn là dữ liệu tham khảo. "
    "Giữ đúng năm, hệ đào tạo, đối tượng và đợt tuyển sinh. "
    "Dẫn [1], [2] tương ứng với trích đoạn hỗ trợ câu trả lời. "
    "Nếu thiếu thông tin trong tài liệu, nói rõ phần chưa tìm thấy."
)


# Chuẩn hóa câu hỏi để khớp cả cách gõ có dấu và không dấu.
def normalize(value):
    value = unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", value))


# Lấy phần chữ từ tin nhắn dạng chuỗi hoặc danh sách khối nội dung.
def message_text(message):
    content = message.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(part.get("text", "") for part in content if part.get("type") == "text")
    return ""


# Nhận diện câu hỏi tra điểm từ tin nhắn mới nhất của người dùng.
def cutoff_question(messages):
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].get("role") == "user":
            break
    else:
        return None

    question = normalize(message_text(messages[index]))
    if POINT_TOPIC.search(question):
        return question
    if not question or len(question.split()) > 12 or DOCUMENT_TOPIC.search(question):
        return None

    # Ghép câu trả lời ngắn vào câu hỏi trước nếu Pipe đang hỏi bổ sung.
    fragments = [question]
    while index >= 2:
        answer, earlier = messages[index - 1], messages[index - 2]
        if (answer.get("role") != "assistant" or earlier.get("role") != "user"
                or not message_text(answer).startswith(CLARIFY)):
            break
        previous = normalize(message_text(earlier))
        fragments.insert(0, previous)
        if POINT_TOPIC.search(previous):
            context = " ".join(fragments[:-1])
            for pattern in (YEAR, PROGRAM_CODE, METHOD_CODE, SUBJECT_GROUP, ROUND):
                if pattern.search(question):
                    context = pattern.sub(" ", context)
            return " ".join((context, question))
        index -= 2
    return None


# Tách năm, phương thức, đợt, loại điểm và tổ hợp để làm điều kiện truy vấn.
def parse_filters(question):
    years = set(YEAR.findall(question))
    if len(years) != 1:
        return CLARIFY + "bạn muốn xem năm tuyển sinh nào? Hãy chọn một năm."
    year = int(years.pop())
    methods = {f"PT{int(value)}" for value in METHOD_CODE.findall(question)}
    thpt = "thi thpt" in question or "thi tot nghiep thpt" in question
    hsa = re.search(r"\b(?:hsa|dgnl|danh gia nang luc)\b", question)
    tsa = re.search(r"\b(?:tsa|dgtd|danh gia tu duy)\b", question)
    combined = "xet tuyen ket hop" in question
    # Ưu tiên mã người dùng ghi rõ rồi mới suy ra mã từ tên phương thức.
    if not methods:
        if thpt and not (hsa or tsa or combined) and (year, "PT3") in METHOD_NAMES:
            methods.add("PT3")
        if year in {2025, 2026}:
            methods.update(code for applies, code in ((hsa, "PT4"), (tsa, "PT5"), (combined, "PT2")) if applies)
    if len(methods) > 1 or not methods and (thpt or hsa or tsa or combined or "hoc ba" in question):
        return CLARIFY + "bạn muốn tra mã phương thức nào theo thông báo năm đó, ví dụ PT3?"

    kind = "FINAL"
    if re.search(r"\b(?:diem san|nguong dau vao|nguong dam bao chat luong dau vao)\b", question):
        kind = "ENTRY_THRESHOLD"
    elif "diem du dieu kien" in question:
        kind = "EARLY_ELIGIBILITY"

    supplemental = re.search(r"\bdot bo sung(?: (\d+))?\b", question)
    if supplemental and not supplemental.group(1):
        return CLARIFY + "bạn muốn xem đợt bổ sung số mấy?"
    if supplemental:
        round_code = f"SUPPLEMENT_{int(supplemental.group(1))}"
    elif "dot chinh" in question:
        round_code = "MAIN"
    elif re.search(r"\bdot \d+\b", question):
        return CLARIFY + "bạn muốn xem đợt chính hay đợt bổ sung số mấy?"
    else:
        round_code = None

    # Mặc định tra điểm xét tuyển. Nếu được hỏi rõ, chọn thang điểm thi gốc.
    basis = "ADMISSION"
    if "diem goc" in question:
        if hsa:
            basis = "HSA_RAW"
        elif tsa:
            basis = "TSA_RAW"
        else:
            return CLARIFY + "bạn muốn xem điểm gốc HSA hay TSA?"

    groups = set(SUBJECT_GROUP.findall(question))
    if len(groups) > 1:
        return CLARIFY + "bạn muốn tra tổ hợp môn nào? Hãy chọn một tổ hợp."
    return {
        "year": year,
        "method": next(iter(methods), None),
        "round": round_code,
        "kind": kind,
        "basis": basis,
        "group": next(iter(groups), "").upper() or None,
    }


# Tìm ngành theo mã, tên viết tắt, tên đầy đủ hoặc một phần tên.
def program_candidates(question, cursor, year):
    codes = {code.upper() for code in PROGRAM_CODE.findall(question)}
    if not codes:
        codes = {PROGRAM_ALIASES[word] for word in question.split() if word in PROGRAM_ALIASES}
    if codes:
        return {code: "" for code in sorted(codes)}

    cursor.execute(
        """
        SELECT code, name, FALSE AS has_results
        FROM haui_admissions.programs
        WHERE code ~ '^[0-9]{7,8}([A-Z][A-Z0-9]*)?$'
        UNION
        SELECT p.code, COALESCE(c.published_program_name, p.name), TRUE
        FROM haui_admissions.admission_cutoffs AS c
        JOIN haui_admissions.programs AS p ON p.id = c.program_id
        WHERE c.admission_year = %s
        ORDER BY has_results DESC, code, name
        """,
        (year,),
    )
    catalog = [(row, normalize(row["name"])) for row in cursor]
    full_matches = [(row, name) for row, name in catalog if name and f" {name} " in f" {question} "]
    if full_matches:
        matches = [
            row for row, name in full_matches
            if not any(f" {name} " in f" {other} " for _, other in full_matches if other != name)
        ]
    else:
        # Bỏ từ đệm và điều kiện lọc để lấy cụm tên ngành viết ngắn.
        phrase = question
        for pattern in (POINT_TOPIC, YEAR, ROUND, METHOD_CODE, SUBJECT_GROUP, PROGRAM_QUERY_FILLER):
            phrase = pattern.sub(" ", phrase)
        phrase = " ".join(phrase.split())
        if len(phrase.split()) < 2:
            return {}
        matches = [row for row, name in catalog if f" {phrase} " in f" {name} "]
        matches = [row for row in matches if row["has_results"]] or matches

    # Gộp các cách gọi khác nhau của cùng ngành theo mã xét tuyển.
    candidates = {}
    for row in matches:
        candidates.setdefault(row["code"], row["name"])
    return candidates


# Mở kết nối chỉ đọc, xác định ngành và lấy các bản ghi điểm tương ứng.
def lookup(dsn, question, filters):
    with closing(psycopg2.connect(dsn, connect_timeout=4)) as connection:
        connection.set_session(readonly=True)
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("SET LOCAL statement_timeout = '4s'")
            candidates = program_candidates(question, cursor, filters["year"])
            if not candidates:
                return CLARIFY + "mình chưa nhận ra ngành bạn hỏi. Bạn thử tên khác hoặc nhập mã xét tuyển."
            if len(candidates) > 1:
                options = [f"- {name} (**{code}**)" if name else f"- **{code}**"
                           for code, name in candidates.items()]
                return CLARIFY + "bạn muốn xem ngành nào? Hãy trả lời bằng mã xét tuyển.\n\n" + "\n".join(options)
            code = next(iter(candidates))
            # Truyền điều kiện dưới dạng tham số SQL, tách khỏi câu lệnh truy vấn.
            parameters = {"code": code, **filters}
            cursor.execute(
                """
                SELECT COALESCE(c.published_program_name, p.name) AS name,
                       p.code, c.admission_year, c.round_code, c.method_code,
                       c.subject_group, c.applicable_groups, c.score, c.score_scale, c.score_basis,
                       c.tie_breaker, c.source_url, c.source_section
                FROM haui_admissions.admission_cutoffs AS c
                JOIN haui_admissions.programs AS p ON p.id = c.program_id
                WHERE p.code = %(code)s AND c.admission_year = %(year)s
                  AND c.cutoff_kind = %(kind)s AND c.score_basis = %(basis)s
                  AND (%(method)s IS NULL OR c.method_code = %(method)s)
                  AND (%(round)s IS NULL OR c.round_code = %(round)s)
                  AND (%(group)s IS NULL OR c.subject_group = %(group)s OR %(group)s = ANY(c.applicable_groups))
                ORDER BY c.round_code, c.method_code, c.subject_group
                """,
                parameters,
            )
            rows = cursor.fetchall()
    if not rows:
        return (
            f"Chưa có bản ghi {KIND_NAMES[filters['kind']].lower()} cho mã **{code}**, "
            f"năm **{filters['year']}**, theo điều kiện bạn đã nêu."
        )
    return format_results(rows, filters["kind"])


def format_score(score):
    return format(Decimal(score).normalize(), "f").replace(".", ",")


# Định dạng bản ghi thành câu trả lời Markdown có thang điểm và nguồn.
def format_results(rows, kind):
    first = rows[0]
    lines = [
        f"**{KIND_NAMES[kind]} {first['name']} ({first['code']}) năm {first['admission_year']}**",
        "",
    ]
    for row in rows:
        method = row["method_code"]
        method_label = METHOD_NAMES.get((row["admission_year"], method))
        if method_label:
            method = f"{method} ({method_label})"
        round_code = row["round_code"]
        round_label = ROUND_NAMES.get(round_code, round_code.replace("SUPPLEMENT_", "đợt bổ sung "))
        groups = row["applicable_groups"] if row["subject_group"] == "ALL" else [row["subject_group"]]
        qualifier = f", tổ hợp {', '.join(groups)}" if groups else ""
        basis = SCORE_NAMES.get(row["score_basis"])
        if row["score_basis"] == "ADMISSION" and method_label and ("HSA" in method_label or "TSA" in method_label):
            basis = "điểm xét tuyển"
        if basis:
            qualifier += f", {basis}"
        line = (
            f"- {method}, {round_label}{qualifier}: "
            f"**{format_score(row['score'])}/{format_score(row['score_scale'])} điểm**."
        )
        if row["tie_breaker"]:
            line += f" Tiêu chí phụ: {row['tie_breaker']}."
        if row["source_section"]:
            line += f" {row['source_section']}."
        line += f" [Nguồn](<{row['source_url']}>)"
        lines.append(line)
    return "\n".join(lines)


def last_user_text(messages):
    return next((message_text(message) for message in reversed(messages)
                 if message.get("role") == "user"), "")


# Ghép mỗi đoạn văn với thông tin nguồn rồi ưu tiên năm và phạm vi phù hợp.
def retrieved_sources(result, limit, question):
    documents = (result.get("documents") or [[]])[0] or []
    metadatas = (result.get("metadatas") or [[]])[0] or []
    sources = []
    for index, document in enumerate(documents[:limit]):
        if not isinstance(document, str) or not document.strip():
            continue
        metadata = (metadatas[index] if index < len(metadatas) else None) or {}
        label = metadata.get("name") or metadata.get("source") or "Tài liệu tuyển sinh HaUI"
        excerpt = document.strip()[:1500]
        sources.append({"source": {"name": label}, "document": [excerpt], "metadata": [metadata]})
    years = set(YEAR.findall(question))
    scopes = set(DOCUMENT_SCOPE.findall(normalize(question)))
    if len(years) == 1:
        year = next(iter(years))
        matching_years = []
        without_year = []
        for source in sources:
            label = source["source"]["name"]
            known_years = set(YEAR.findall(normalize(label)))
            if not known_years:
                date = re.match(r"(20\d{2})\d{4}", label)
                known_years = {date[1]} if date else set()
            if year in known_years:
                matching_years.append(source)
            elif not known_years:
                without_year.append(source)
        # Nếu thiếu đoạn đúng năm, giữ các đoạn chưa xác định được năm.
        sources = matching_years or without_year
    if scopes:
        matching_scope = [
            source for source in sources
            if scopes.issubset(DOCUMENT_SCOPE.findall(normalize(source["source"]["name"])))
        ]
        if matching_scope:
            return matching_scope
    return sources


# Đọc trực tiếp mức học phí mỗi tín chỉ khi xác định được một file phù hợp.
async def lookup_credit_fee(client, base, question, sources):
    normalized = normalize(question)
    scopes = set(DOCUMENT_SCOPE.findall(normalized))
    if "hoc phi" not in normalized or "tin chi" not in normalized or not scopes or len(set(YEAR.findall(question))) != 1:
        return None
    matches = [
        source for source in sources
        if scopes.issubset(DOCUMENT_SCOPE.findall(normalize(source["source"]["name"])))
    ]
    ids = {source["metadata"][0].get("file_id") for source in matches}
    if len(ids) != 1:
        return None
    file_id = next(iter(ids))
    if not isinstance(file_id, str) or not FILE_ID.fullmatch(file_id):
        return None
    try:
        response = await client.get(f"{base}/api/v1/files/{file_id}/data/content", timeout=12)
        response.raise_for_status()
        document = response.json().get("content")
    except (httpx.HTTPError, ValueError):
        return None
    if not isinstance(document, str):
        return None
    # Chỉ trả số tiền trực tiếp khi tìm thấy một mức học phí duy nhất.
    fees = {re.sub(r"[.,]", "", amount) for amount in CREDIT_FEE.findall(document)}
    if len(fees) != 1:
        return None
    amount = f"{int(next(iter(fees))):,}".replace(",", ".")
    return amount, matches[0]


# Ghép hướng dẫn, câu hỏi gần đây và nguồn đánh số thành đầu vào của model.
def rag_messages(messages, sources):
    current = next((index for index in range(len(messages) - 1, -1, -1)
                    if messages[index].get("role") == "user"), len(messages))
    history = [
        {"role": message["role"], "content": message_text(message)[-800:]}
        for message in messages[max(0, current - 6):current]
        if message.get("role") == "user" and message_text(message).strip()
    ][-2:]
    excerpts = "\n\n".join(
        f"[{number}] {source['source']['name']}\n{source['document'][0]}"
        for number, source in enumerate(sources, start=1)
    )
    return [
        {"role": "system", "content": RAG_SYSTEM_PROMPT},
        *history,
        {"role": "user", "content": f"Trích đoạn tham khảo:\n{excerpts}\n\nCâu hỏi:\n{last_user_text(messages)}"},
    ]


# Open WebUI gọi lớp này để kết hợp SQL và kho Kiến thức trong một chatbot.
class Pipe:
    # Các ô cài đặt quản trị cho kết nối PostgreSQL, model và bộ tài liệu.
    class Valves(BaseModel):
        POSTGRES_DSN: str = ""
        RAG_MODEL_ID: str = ""
        RAG_KNOWLEDGE_ID: str = ""
        RAG_TOP_K: int = Field(default=3, ge=1, le=6)
        WEBUI_INTERNAL_PORT: int = Field(default=8080, ge=1, le=65535)

    def __init__(self):
        self.valves = self.Valves()

    # Tìm tài liệu phù hợp rồi phát dần câu trả lời của model.
    async def rag(self, body, request, event_emitter):
        model_id = self.valves.RAG_MODEL_ID.strip()
        if not model_id or model_id == body.get("model"):
            yield "Cần cấu hình RAG_MODEL_ID cho chatbot HaUI."
            return
        # Lấy thông tin đăng nhập từ header hoặc cookie của Open WebUI.
        authorization = request.headers.get("authorization") if request else None
        if not authorization and request and request.cookies.get("token"):
            authorization = f"Bearer {request.cookies['token']}"
        if not authorization:
            yield "Không xác thực được phiên Open WebUI để tra cứu kho Kiến thức."
            return
        messages = [m for m in body["messages"] if m.get("role") in {"system", "user", "assistant"}]
        payload = {
            "model": model_id,
            "messages": [{"role": m["role"], "content": message_text(m)} for m in messages[-7:]],
            "stream": True,
            "max_tokens": 260,
        }
        knowledge_id = self.valves.RAG_KNOWLEDGE_ID.strip()
        base = f"http://127.0.0.1:{self.valves.WEBUI_INTERNAL_PORT}"
        headers = {"Authorization": authorization}
        answered = False
        try:
            # Tra tài liệu và gọi model với quyền của người đang đăng nhập.
            async with httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(120, connect=5), trust_env=False) as client:
                if knowledge_id:
                    question = last_user_text(messages)
                    # Lấy các đoạn ứng viên từ bộ Kiến thức trước khi gọi model.
                    retrieval = await client.post(
                        f"{base}/api/v1/retrieval/query/collection",
                        json={"collection_names": [knowledge_id], "query": question,
                              "k": self.valves.RAG_TOP_K, "k_reranker": self.valves.RAG_TOP_K},
                        timeout=35,
                    )
                    retrieval.raise_for_status()
                    sources = retrieved_sources(retrieval.json(), self.valves.RAG_TOP_K, question)
                    if not sources:
                        yield "Mình chưa tìm thấy đoạn tài liệu HaUI phù hợp với câu hỏi này."
                        return
                    fee = await lookup_credit_fee(client, base, question, sources)
                    if fee:
                        amount, source = fee
                        if event_emitter is not None:
                            await event_emitter({"type": "source", "data": source})
                        yield f"Học phí theo thông báo tuyển sinh của HaUI là **{amount} đồng/tín chỉ**. [1]"
                        return
                    payload["messages"] = rag_messages(messages, sources)
                    if event_emitter is not None:
                        for source in sources:
                            await event_emitter({"type": "source", "data": source})
                # Nếu để trống ID bộ kiến thức, có thể dùng preset đã gắn sẵn tài liệu.
                async with client.stream("POST", f"{base}/api/chat/completions", json=payload) as response:
                    response.raise_for_status()
                    # Đọc từng sự kiện rồi gửi phần văn bản mới lên giao diện.
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        event = json.loads(data)
                        if event.get("error"):
                            raise ValueError("generation error")
                        if not knowledge_id and event_emitter is not None:
                            for source in event.get("sources") or []:
                                await event_emitter({"type": "source", "data": source})
                        choices = event.get("choices") or []
                        if choices:
                            content = choices[0].get("delta", {}).get("content")
                            if isinstance(content, str) and content:
                                answered = True
                                yield content
            if not answered:
                yield "Kho Kiến thức đã được gọi nhưng model chưa trả về câu trả lời."
        except httpx.TimeoutException as exc:
            log.warning("HaUI: RAG request timed out (%s)", type(exc).__name__)
            yield "\n\nPhần trả lời từ tài liệu hết thời gian chờ." if answered else (
                "Tra cứu hoặc sinh câu trả lời từ tài liệu quá thời gian chờ. Bạn có thể thử lại với câu hỏi ngắn hơn."
            )
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            log.warning("HaUI: RAG request failed (%s)", type(exc).__name__)
            yield "\n\nKhông nhận được phần còn lại của câu trả lời." if answered else (
                "Chưa tra cứu được kho Kiến thức HaUI. Hãy kiểm tra ID bộ kiến thức và quyền truy cập."
            )

    async def pipe(self, body: dict, __request__=None, __event_emitter__=None, __task__=None, __task_body__=None):
        # Xử lý tác vụ nền ngay trong Pipe để giảm lượt gọi model.
        if __task__ == "title_generation":
            question = last_user_text((__task_body__ or {}).get("messages") or [])
            return json.dumps({"title": " ".join(question.split())[:72] or "Tuyển sinh HaUI"}, ensure_ascii=False)
        if __task__ == "tags_generation":
            return '{"tags":["HaUI"]}'
        if __task__ == "follow_up_generation":
            return '{"follow_ups":[]}'
        if __task__:
            return ""
        if not body.get("messages"):
            return "Bạn hãy nhập câu hỏi tuyển sinh HaUI."
        # Nếu nhận ra câu hỏi điểm, tra SQL. Các câu còn lại đi qua kho tài liệu.
        question = cutoff_question(body["messages"])
        if question is None:
            if not last_user_text(body["messages"]).strip():
                return "Bạn hãy nhập câu hỏi tuyển sinh HaUI."
            return self.rag(body, __request__, __event_emitter__)
        filters = parse_filters(question)
        if isinstance(filters, str):
            return filters
        if not self.valves.POSTGRES_DSN.strip():
            return "Chưa cấu hình kết nối PostgreSQL cho chatbot HaUI."
        try:
            # Chạy truy vấn đồng bộ ở luồng riêng để không chặn Open WebUI.
            return await asyncio.to_thread(lookup, self.valves.POSTGRES_DSN, question, filters)
        except psycopg2.Error as exc:
            log.warning("HaUI: PostgreSQL lookup failed (%s)", type(exc).__name__)
            return "Chưa tra cứu được PostgreSQL. Hãy kiểm tra kết nối và quyền đọc dữ liệu."
