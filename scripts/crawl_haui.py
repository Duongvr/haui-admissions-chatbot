"""Collect public HaUI admissions articles as Markdown for review."""

import argparse
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

# Trên Windows, dùng kho chứng chỉ hệ điều hành trước khi nạp thư viện gửi HTTPS.
if __name__ == "__main__" and sys.platform == "win32" and sys.version_info >= (3, 10):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        import truststore
    except ModuleNotFoundError as exc:
        if exc.name != "truststore":
            raise
        sys.exit("Thiếu truststore. Chạy: python -m pip install -r scripts/requirements-crawler.txt")
    truststore.inject_into_ssl()

import requests
from bs4 import BeautifulSoup, Comment, NavigableString, Tag


# Khai báo hai website HaUI, mẫu URL bài viết và các từ khóa tuyển sinh.
BASE = "https://tuyensinh.haui.edu.vn"
HOST = urlsplit(BASE).hostname
MAIN_HOST = "www.haui.edu.vn"
AGENT = "HaUIAdmissionsCrawler"
ARTICLE = re.compile(r"^/([\w-]+)/([\w-]+)/([0-9a-f]{24})/?$", re.I)
MAIN_ARTICLE = re.compile(r"^/vn/(?:page/)?([\w-]+)/[\w-]+/([0-9]+)/?$", re.I)
ADMISSIONS_TOPIC = re.compile(
    r"\b(?:tuyen sinh|xet tuyen|trung tuyen|nhap hoc|diem chuan|diem san|hoc phi|"
    r"nguong dam bao chat luong dau vao)\b"
)
DATE = re.compile(r"\b\d{1,2}/\d{1,2}/20\d{2}\b")
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCKS = HEADINGS | {"p", "table", "ol", "ul", "figure", "blockquote", "img"}
RELATED = ("tin cung chuyen muc", "tin lien quan", "bai viet lien quan",
           "tin khac", "search by tags", "co so chinh", "binh luan")


# Đưa chữ về dạng không dấu, viết thường để so khớp tiêu đề và từ khóa.
def normalized(value):
    value = unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(
        char for char in value if not unicodedata.combining(char)
    )))


# Tạo link đầy đủ từ link tương đối và bỏ phần neo sau dấu #.
def public_url(value, base=BASE):
    if not value.strip():
        return ""
    try:
        parsed = urlsplit(urljoin(base, value.strip()))
    except ValueError:
        return ""
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return parsed._replace(fragment="").geturl()
    return ""


# Chỉ nhận URL có cấu trúc bài viết trên hai website HaUI được hỗ trợ.
def article_url(value, base=BASE):
    url = public_url(value, base)
    parsed = urlsplit(url)
    host = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    if host == HOST and ARTICLE.fullmatch(path):
        return f"{BASE}{path}"
    if host in {MAIN_HOST, "haui.edu.vn"} and MAIN_ARTICLE.fullmatch(path):
        return f"https://{MAIN_HOST}{path}"
    return ""


# Mỗi website có một phiên gửi yêu cầu và bộ quy tắc robots.txt riêng.
class Crawler:
    def __init__(self, delay, host=HOST):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = AGENT
        self.host = host
        self.delay = delay
        self.last_request = 0
        self.robots = None

    # Kiểm tra HTTPS, tên miền và quyền crawl ở mỗi bước chuyển hướng.
    def get(self, url):
        for _ in range(5):
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.netloc.lower() != self.host:
                raise ValueError(f"URL hoặc chuyển hướng ngoài {self.host}.")
            if self.robots and not self.robots.can_fetch(AGENT, url):
                raise ValueError(f"robots.txt không cho phép lấy {url}")
            # Chờ phần thời gian còn thiếu để giữ khoảng cách giữa hai yêu cầu.
            time.sleep(max(0, self.delay - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            response = self.session.get(url, timeout=(8, 25), allow_redirects=False)
            if not response.is_redirect:
                return response
            url = urljoin(url, response.headers["Location"])
        raise ValueError("Quá nhiều chuyển hướng.")

    # Đọc robots.txt và điều chỉnh thời gian chờ theo quy tắc của website.
    def load_robots(self):
        robots_url = f"https://{self.host}/robots.txt"
        response = self.get(robots_url)
        if response.status_code in {404, 410}:
            return
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip()
        try:
            body = response.content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("robots.txt không phải văn bản UTF-8 hợp lệ.") from exc
        if response.status_code != 200 or content_type.lower() == "text/html" or body.lstrip().startswith("<"):
            page = BeautifulSoup(body, "html.parser")
            heading = page.find(["title", "h1"])
            label = heading.get_text(" ", strip=True)[:120] if heading else ""
            details = f"HTTP {response.status_code}, Content-Type: {content_type or 'không có'}"
            if response.url and response.url != robots_url:
                details += f", đường dẫn sau chuyển hướng: {urlsplit(response.url).path}"
            if label:
                details += f", tiêu đề: {label!r}"
            raise ValueError(f"Phản hồi robots.txt không hợp lệ ({details}). "
                             "Để xử lý một trang công khai đã lưu, dùng --html cùng --url.")
        self.robots = RobotFileParser()
        self.robots.parse(body.splitlines())
        rate = self.robots.request_rate(AGENT)
        if rate and rate.requests:
            self.delay = max(self.delay, rate.seconds / rate.requests)
        self.delay = max(self.delay, self.robots.crawl_delay(AGENT) or 0)

    # Tải trang và chuyển HTML thành cây thẻ để trích nội dung.
    def soup(self, url):
        response = self.get(url)
        response.raise_for_status()
        if "html" not in response.headers.get("Content-Type", "").lower():
            raise ValueError("Máy chủ không trả về HTML.")
        return BeautifulSoup(response.content, "html.parser", from_encoding="utf-8")


# Chuyển chữ, xuống dòng, ảnh và liên kết thành nội dung dùng trong Markdown.
def inline(node, url):
    if isinstance(node, Comment):
        return ""
    if isinstance(node, NavigableString):
        return re.sub(r"\s+", " ", str(node))
    if node.name == "br":
        return "\n"
    if node.name == "img":
        src = public_url(node.get("data-src") or node.get("src") or "", url)
        label = (node.get("alt") or "Ảnh trong bài").strip()
        return f"\n[{label}](<{src}>)\n" if src and src != url else ""
    content = "".join(inline(child, url) for child in node.children)
    if node.name == "a" and node.get("href"):
        href = public_url(node["href"], url)
        if href:
            return f"[{content.strip() or 'Tệp đính kèm'}](<{href}>)"
    return content


# Đặt từng ô HTML vào lưới rồi xuất lưới thành bảng Markdown.
def render_table(table, url):
    grid = {}
    rows = [row for row in table.find_all("tr") if row.find_parent("table") is table]
    for y, row in enumerate(rows):
        x = 0
        for cell in row.find_all(["th", "td"], recursive=False):
            while (y, x) in grid:
                x += 1
            value = inline(cell, url).strip().replace("|", r"\|").replace("\n", "<br>")
            col_span = span_size(cell.get("colspan"))
            row_span = span_size(cell.get("rowspan"))
            # Lặp nội dung của ô gộp tại những hàng và cột mà ô đó chiếm.
            for dy in range(min(row_span, len(rows) - y)):
                for dx in range(col_span):
                    grid[y + dy, x + dx] = value
            x += col_span
    if not grid:
        return ""
    width = max(column for _, column in grid) + 1
    lines = [
        "| " + " | ".join(grid.get((row, col), "") for col in range(width)) + " |"
        for row in range(len(rows))
    ]
    lines.insert(1, "| " + " | ".join(["---"] * width) + " |")
    return "\n".join(lines)


def span_size(value):
    return min(100, max(1, int(value))) if value and re.fullmatch(r"\d{1,3}", value) else 1


def render(node, url):
    if node.name == "table":
        return render_table(node, url)
    if node.name in {"ul", "ol"}:
        items = node.find_all("li", recursive=False)
        return "\n".join(
            f"{str(i) + '.' if node.name == 'ol' else '-'} {inline(item, url).strip()}"
            for i, item in enumerate(items, 1)
        )
    if node.name in HEADINGS:
        return "### " + inline(node, url).strip()
    return inline(node, url).strip()


# Duyệt từ sau tiêu đề đến hết vùng bài hoặc đến mục tin liên quan.
def following_blocks(heading, container=None):
    emitted = set()
    for node in heading.next_elements:
        if container is not None and not any(parent is container for parent in node.parents):
            break
        if not isinstance(node, Tag) or heading in node.parents:
            continue
        if node.name in {"footer", "aside", "nav"}:
            break
        if node.name in HEADINGS and any(
            normalized(node.get_text(" ", strip=True)).startswith(prefix)
            for prefix in RELATED
        ):
            break
        # Bỏ thẻ con nếu khối cha đã được lấy để tránh lặp nội dung.
        if any(id(parent) in emitted for parent in node.parents):
            continue
        if (node.name in BLOCKS or node.name == "a" and node.get("href")
                or node.name == "div" and isinstance(node.string, NavigableString)
                and not node.find(True) and node.string.strip()):
            emitted.add(id(node))
            yield node


# Chọn cách tìm tiêu đề theo bố cục của từng website rồi trích nội dung bài.
def extract_article(soup, url):
    parts = urlsplit(url)
    for node in soup.select("script, style, noscript, header, nav, footer, aside"):
        node.decompose()
    container = None
    if parts.netloc == MAIN_HOST:
        category, article_id = MAIN_ARTICLE.fullmatch(parts.path).groups()
        article_id = f"haui-{article_id}"
        container = soup.select_one(".irs-blog-single-col .irs-blog-col")
        heading = container.select_one(".pTitle") if container else None
    else:
        category, slug, article_id = ARTICLE.fullmatch(parts.path).groups()
        heading = next(
            (node for node in soup.find_all(list(HEADINGS))
             if normalized(node.get_text(" ", strip=True)) == normalized(slug)),
            None,
        )
    if heading is None or not heading.get_text(strip=True):
        raise ValueError("Không tìm được tiêu đề bài. Kiểm tra HTML và URL gốc.")

    title = heading.get_text(" ", strip=True)
    if container is not None:
        info = container.select_one(".irs-info-text")
        date_match = DATE.search(info.get_text(" ", strip=True)) if info else None
        if info:
            info.decompose()
    else:
        near_heading = []
        for node in heading.next_elements:
            if isinstance(node, Tag) and (node.name in HEADINGS or node.name == "table"):
                break
            if isinstance(node, NavigableString) and heading not in node.parents:
                near_heading.append(str(node))
                if len(near_heading) == 12:
                    break
        date_match = DATE.search(" ".join(near_heading))
    published = (
        datetime.strptime(date_match.group(), "%d/%m/%Y").strftime("%d/%m/%Y")
        if date_match else "Chưa xác định"
    )
    # Ngày đăng lấy từ trang, còn năm tuyển sinh được suy ra từ tiêu đề.
    year = re.findall(r"\b20\d{2}\b", title)
    admissions_year = year[0] if len(set(year)) == 1 else "Chưa xác định"
    article_blocks = list(following_blocks(heading, container))
    blocks = [render(node, url) for node in article_blocks]
    body = "\n\n".join(
        block for block in blocks if block and not re.fullmatch(
            r"\d{1,2}/\d{1,2}/20\d{2}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?(?:\s+\d+)?",
            block,
        )
    )
    if not body:
        raise ValueError("Không trích được nội dung bài.")
    metadata = [
        f"# {title}", "",
        f"- Ngày đăng: {published}", f"- Năm: {admissions_year}",
        f"- Chuyên mục: {category}", f"- Nguồn: {url}",
        "", "## Nội dung", "", body,
    ]
    if any(node.name == "img" or node.find("img") for node in article_blocks):
        metadata.extend(["", "> Kiểm tra ảnh đính kèm trước khi sử dụng số liệu."])
    return article_id, "\n".join(metadata) + "\n"


# Dùng mã bài làm tên file để có thể cập nhật bài ở cùng một vị trí.
def write_article(folder, article_id, markdown):
    path = folder / f"{article_id}.md"
    if path.exists() and path.read_text(encoding="utf-8") == markdown:
        return "Giữ nguyên", path
    status = "Cập nhật" if path.exists() else "Đã lưu"
    # Ghi xong file tạm trước khi thay file đích để tránh bản ghi dở.
    with NamedTemporaryFile(mode="w", dir=folder, encoding="utf-8",
                            newline="\n", delete=False) as temporary:
        temporary.write(markdown)
    Path(temporary.name).replace(path)
    return status, path


def report_tls_error(exc):
    print(f"Không xác thực được chứng chỉ HTTPS: {exc}", file=sys.stderr)
    print("Mở trang HaUI trong trình duyệt để kiểm tra chứng chỉ. "
          "Nếu mạng yêu cầu CA riêng, đặt REQUESTS_CA_BUNDLE tới tệp PEM "
          "do quản trị mạng cung cấp rồi thử lại.", file=sys.stderr)


# Duyệt các trang chuyên mục của cổng tuyển sinh và gom bài theo mã.
def collect_links(crawler, sections, pages, limit):
    links = {}
    for section in sections:
        for page in range(1, pages + 1):
            url = f"{BASE}/{section}/?page={page}"
            batch = {}
            for anchor in crawler.soup(url).select("a[href]"):
                link = article_url(anchor["href"], url)
                if link and urlsplit(link).netloc == HOST:
                    batch.setdefault(link.rsplit("/", 1)[1], link)
            new = batch.keys() - links.keys()
            for article_id, link in batch.items():
                links.setdefault(article_id, link)
                if len(links) >= limit:
                    return list(links.values())
            if not new:
                break
    return list(links.values())


def listing_date(anchor):
    meta = anchor.parent.find_next_sibling(class_="entry-meta")
    match = DATE.search(meta.get_text(" ", strip=True)) if meta else None
    if match:
        try:
            return datetime.strptime(match.group(), "%d/%m/%Y").date()
        except ValueError:
            pass
    return None


# Quét trang chính, lọc tiêu đề theo chủ đề và lọc ngày đăng nếu có yêu cầu.
def collect_main_site_links(crawler, section, pages, limit, since_year):
    base = f"https://{MAIN_HOST}/vn/{section}"
    today = datetime.now().date()
    since = today.replace(year=since_year, month=1, day=1) if since_year else None
    links = {}
    for page_number in range(1, pages + 1):
        url = base if page_number == 1 else f"{base}/{page_number}"
        soup = crawler.soup(url)
        for anchor in soup.select(".entry-title a[href]"):
            link = article_url(anchor["href"], url)
            if not link.startswith(base + "/") or not ADMISSIONS_TOPIC.search(
                    normalized(anchor.get_text(" ", strip=True))):
                continue
            if since:
                published = listing_date(anchor)
                if published is None or not since <= published <= today:
                    continue
            links.setdefault(link.rsplit("/", 1)[1], link)
            if len(links) >= limit:
                return list(links.values())
        next_page = f"{base}/{page_number + 1}"
        if not any(public_url(anchor["href"], url) == next_page
                   for anchor in soup.select(".pagination a[href]")):
            break
    return list(links.values())


# Đọc tham số, chọn nguồn đầu vào và điều phối quá trình tải, trích, lưu bài.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", action="append", help="URL bài công khai, có thể lặp lại.")
    parser.add_argument("--html", type=Path, help="Tệp HTML đã lưu. Dùng với một --url để ghi nguồn.")
    parser.add_argument("--section", action="append", choices=(
        "tin-tuc", "tuyen-sinh-dai-hoc-chinh-quy", "thac-si", "hoi-dap",
    ), help="Chuyên mục cần quét, mặc định là tin-tuc.")
    parser.add_argument("--main-site", action="store_true",
                        help="Tự tìm bài tuyển sinh trên www.haui.edu.vn.")
    parser.add_argument("--main-section", choices=("thong-bao", "tin-tuc"),
                        help="Mục của trang chính, mặc định là thong-bao.")
    parser.add_argument("--since-year", type=int,
                        help="Với --main-site, chỉ lấy bài đăng từ ngày 1/1 của năm này đến hôm nay.")
    parser.add_argument("--pages", type=int,
                        help="Số trang tối đa mỗi chuyên mục (mặc định 10 với --main-site, thường là 1).")
    parser.add_argument("--limit", type=int, default=10, help="Số bài tối đa mỗi lượt.")
    parser.add_argument("--delay", type=float, default=2, help="Giây nghỉ giữa yêu cầu.")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1]
                        / "data" / "input" / "haui_crawl")
    args = parser.parse_args()
    if (args.pages is not None and args.pages < 1
            or args.limit < 1 or not 1 <= args.delay < float("inf")):
        parser.error("pages và limit phải dương, delay phải từ 1 giây trở lên.")
    if args.main_site and (args.url or args.section):
        parser.error("--main-site tự tìm bài, hãy chạy riêng với --url và --section.")
    if not args.main_site and (args.main_section or args.since_year is not None):
        parser.error("--main-section và --since-year dùng cùng --main-site.")
    if args.since_year is not None and not 2000 <= args.since_year <= datetime.now().year:
        parser.error("--since-year phải từ năm 2000 đến năm hiện tại.")
    if args.html and (len(args.url or []) != 1 or args.section):
        parser.error("--html cần đúng một --url bài gốc, không dùng cùng --section.")

    # Bỏ link trùng theo tên miền và mã bài.
    if args.url:
        urls = {}
        for value in args.url:
            url = article_url(value)
            if not url:
                parser.error(f"Cần URL của một bài trên tuyensinh.haui.edu.vn hoặc www.haui.edu.vn: {value}")
            urls.setdefault(urlsplit(url).netloc + "/" + url.rsplit("/", 1)[1], url)
        links = list(urls.values())[:args.limit]

    # Chế độ ngoại tuyến đọc HTML đã lưu. URL gốc dùng để ghi nguồn và nối link.
    if args.html:
        try:
            if not args.html.is_file():
                raise ValueError(f"Không tìm thấy tệp tại {args.html.resolve()}. "
                                 "Lưu bài bằng Ctrl+S rồi nhập đường dẫn đầy đủ của tệp HTML.")
            soup = BeautifulSoup(args.html.read_bytes(), "html.parser", from_encoding="utf-8")
            article_id, markdown = extract_article(soup, links[0])
            args.output.mkdir(parents=True, exist_ok=True)
            status, path = write_article(args.output, article_id, markdown)
            print(f"{status}: {path}")
        except (ValueError, OSError) as exc:
            print(f"Không thể nhập HTML: {exc}", file=sys.stderr)
            return 1
        return 0

    # Tìm link từ chuyên mục nếu người chạy chưa chỉ định bài.
    crawlers = {}
    try:
        if not args.url:
            host = MAIN_HOST if args.main_site else HOST
            crawler = Crawler(args.delay, host)
            crawler.load_robots()
            crawlers[host] = crawler
            if args.main_site:
                links = collect_main_site_links(crawler, args.main_section or "thong-bao",
                                                args.pages or 10, args.limit, args.since_year)
            else:
                links = collect_links(crawler, args.section or ["tin-tuc"], args.pages or 1, args.limit)
        if not links:
            raise ValueError("Không thấy bài phù hợp. Thử tăng --pages hoặc chỉ định --url.")
        args.output.mkdir(parents=True, exist_ok=True)
    except requests.exceptions.SSLError as exc:
        report_tls_error(exc)
        return 1
    except (ValueError, OSError, requests.RequestException) as exc:
        print(f"Không thể bắt đầu crawl: {exc}", file=sys.stderr)
        return 1

    failures = 0
    # Ghi nhớ website không khởi tạo được để bỏ qua các bài còn lại của website đó.
    unavailable_hosts = set()
    for url in links:
        host = urlsplit(url).netloc
        if host in unavailable_hosts:
            failures += 1
            continue
        try:
            if host not in crawlers:
                crawler = Crawler(args.delay, host)
                crawler.load_robots()
                crawlers[host] = crawler
            crawler = crawlers[host]
            article_id, markdown = extract_article(crawler.soup(url), url)
            status, path = write_article(args.output, article_id, markdown)
            print(f"{status}: {path}")
        except (ValueError, OSError, requests.RequestException) as exc:
            failures += 1
            if host not in crawlers:
                unavailable_hosts.add(host)
            if isinstance(exc, requests.exceptions.SSLError):
                report_tls_error(exc)
            else:
                print(f"Lỗi khi lấy {url}: {exc}", file=sys.stderr)
            if isinstance(exc, requests.HTTPError) and exc.response.status_code in {429, 503}:
                print("Máy chủ đang giới hạn hoặc bận. Dừng lượt crawl.", file=sys.stderr)
                return 1
    print(f"Hoàn tất: {len(links) - failures}/{len(links)} bài.")
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
