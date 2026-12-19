(() => {
	const schoolLogo = document.currentScript?.dataset.logoUrl;
	const logoImages = 'img[src="/static/favicon.png"], img[src="/favicon.png"], img[src^="/api/v1/models/model/profile/image?"]';
	const admissionsUrl = 'https://tuyensinh.haui.edu.vn/';
	// Mỗi thẻ gồm tên, mô tả và câu hỏi điền sẵn.
	const topics = [
		['Điểm chuẩn', 'Tra theo ngành, năm và phương thức', 'Điểm chuẩn ngành Tự động hóa HaUI năm 2025 theo PT3 là bao nhiêu?'],
		['Ngành đào tạo', 'Tìm hiểu các ngành và chương trình học', 'HaUI tuyển sinh những ngành đại học chính quy nào trong năm 2026?'],
		['Hồ sơ xét tuyển', 'Xem giấy tờ và cách nộp hồ sơ', 'Hồ sơ xét tuyển đại học chính quy HaUI năm 2026 gồm những giấy tờ gì?'],
		['Học phí', 'Tra mức học phí theo chương trình', 'HaUI công bố học phí đại học chính quy năm 2026 như thế nào?']
	];

	function fillQuestion(pane, question) {
		const input = pane.querySelector('#chat-input');
		if (!input) return;
		input.focus();
		if (input instanceof HTMLTextAreaElement) {
			input.setRangeText(question, 0, input.value.length, 'end');
			input.dispatchEvent(new Event('input', { bubbles: true }));
		} else if (input.isContentEditable) {
			// Dùng lệnh chỉnh sửa của trình duyệt để ô chat nhận nội dung và cho phép hoàn tác.
			const range = document.createRange();
			range.selectNodeContents(input);
			const selection = window.getSelection();
			selection.removeAllRanges();
			selection.addRange(range);
			document.execCommand('insertText', false, question);
		}
	}

	// Tạo phần chào và các thẻ gợi ý cho màn hình chat mới.
	function createWelcome(pane) {
		const welcome = document.createElement('section');
		welcome.className = 'haui-welcome';
		welcome.setAttribute('aria-labelledby', 'haui-welcome-title');
		welcome.innerHTML = `
			<div class="haui-intro">
				<h2 id="haui-welcome-title">Bạn muốn tìm hiểu gì về tuyển sinh?</h2>
				<p>Tra cứu thông tin tuyển sinh Đại học Công nghiệp Hà Nội ngay trong cuộc trò chuyện.</p>
				<div class="haui-intro-actions">
					<a href="${admissionsUrl}" target="_blank" rel="noopener noreferrer">Trang tuyển sinh HaUI <span aria-hidden="true">↗</span></a>
					<button type="button" id="haui-theme-toggle" class="haui-quiet-button"></button>
				</div>
			</div>
			<div class="haui-topics" aria-label="Gợi ý câu hỏi"></div>`;
		const theme = welcome.querySelector('#haui-theme-toggle');
		updateThemeLabel(theme);
		theme.addEventListener('click', toggleTheme);
		const list = welcome.querySelector('.haui-topics');
		for (const [title, detail, question] of topics) {
			const button = document.createElement('button');
			button.type = 'button';
			button.className = 'haui-topic';
			const label = document.createElement('strong');
			label.textContent = title;
			const description = document.createElement('span');
			description.textContent = detail;
			const arrow = document.createElement('span');
			arrow.className = 'haui-topic-arrow';
			arrow.setAttribute('aria-hidden', 'true');
			arrow.textContent = '→';
			button.append(label, description, arrow);
			button.addEventListener('click', () => fillQuestion(pane, question));
			list.append(button);
		}
		return welcome;
	}

	function updateThemeLabel(button = document.getElementById('haui-theme-toggle')) {
		if (!button) return;
		const label = document.documentElement.classList.contains('dark') ? 'Chế độ sáng' : 'Chế độ tối';
		if (button.textContent !== label) button.textContent = label;
	}

	function toggleTheme() {
		const root = document.documentElement;
		const dark = !root.classList.contains('dark');
		localStorage.setItem('theme', dark ? 'dark' : 'light');
		root.classList.remove('oled-dark', 'her');
		root.classList.toggle('dark', dark);
		root.classList.toggle('light', !dark);
		// Xóa các màu nền còn sót lại từ giao diện tối trước đó.
		for (const shade of [800, 850, 900, 950]) root.style.removeProperty(`--color-gray-${shade}`);
		document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#1b1819' : '#f8f6f3');
		window.applyTheme?.();
		updateThemeLabel();
	}

	function syncThemeSetting() {
		const setting = document.querySelector('#tab-general select:has(option[value="oled-dark"])');
		const saved = localStorage.getItem('theme');
		if (setting && saved && setting.value !== saved && [...setting.options].some((option) => option.value === saved)) {
			setting.value = saved;
			setting.dispatchEvent(new Event('change', { bubbles: true }));
		}
	}

	// Đổi tên thanh bên, gom công cụ và hiện chú thích cho lịch sử chat.
	function improveSidebar() {
		const sidebar = document.getElementById('sidebar');
		if (!sidebar) return;
		const sidebarName = sidebar.querySelector('#sidebar-webui-name')?.firstChild;
		if (sidebarName instanceof Text && sidebarName.data.trim() === 'Open WebUI') {
			sidebarName.data = 'HaUI Chatbot';
		}
		const menu = sidebar.querySelector('#pinned-menu-items-list');
		const folders = sidebar.querySelector('#sidebar-folders-button')?.closest('div.relative');
		folders?.classList.add('haui-folder-section');
		if (menu && !sidebar.querySelector('.haui-sidebar-tools') && (folders || menu.querySelector('[data-id]'))) {
			const tools = document.createElement('button');
			tools.type = 'button';
			tools.className = 'haui-sidebar-tools haui-quiet-button';
			function showTools(open) {
				sidebar.classList.toggle('haui-sidebar-simple', !open);
				tools.setAttribute('aria-expanded', String(open));
				tools.textContent = open ? 'Ẩn công cụ khác' : 'Công cụ khác';
			}
			showTools(false);
			tools.addEventListener('click', () => showTools(tools.getAttribute('aria-expanded') !== 'true'));
			menu.before(tools);
		}
		for (const title of sidebar.querySelectorAll('[id="sidebar-chat-item"] a[href^="/c/"] [dir="auto"].truncate')) {
			const text = title.textContent.trim();
			if (text && title.title !== text) title.title = text;
		}
		for (const dot of sidebar.querySelectorAll('[id="sidebar-chat-item"] .bg-sky-500.rounded-full:not([title])')) {
			dot.title = 'Cuộc trò chuyện chưa đọc';
			dot.setAttribute('role', 'img');
			dot.setAttribute('aria-label', dot.title);
		}
	}

	const composerLabels = {
		'Model controls': 'Tùy chỉnh mô hình', 'Điều khiển mô hình': 'Tùy chỉnh mô hình',
		'Voice Input': 'Nhập bằng giọng nói', 'Nhập liệu bằng Giọng nói': 'Nhập bằng giọng nói',
		'Voice mode': 'Gọi thoại', 'Chế độ giọng nói': 'Gọi thoại',
		'Return to call': 'Quay lại cuộc gọi', 'Quay lại cuộc gọi': 'Quay lại cuộc gọi'
	};

	// Thêm nhãn cho nút điều khiển và dòng lưu ý dưới ô nhập.
	function improveComposer(pane) {
		const composer = pane?.querySelector('#message-input-container');
		const form = composer?.closest('form');
		if (!form) return;
		if (!form.querySelector('.haui-admissions-note')) {
			const note = document.createElement('p');
			note.className = 'haui-admissions-note';
			note.innerHTML = `Thông tin chỉ để tham khảo. Đối chiếu với <a href="${admissionsUrl}" target="_blank" rel="noopener noreferrer">thông báo chính thức của HaUI</a>.`;
			form.append(note);
		}
		for (const button of composer.querySelectorAll('button[aria-label]')) {
			const label = composerLabels[button.getAttribute('aria-label')];
			if (typeof label !== 'string') continue;
			button.title = label;
			if (label === 'Gọi thoại' || label === 'Quay lại cuộc gọi') button.dataset.hauiVoice = label;
			if (label === 'Tùy chỉnh mô hình') button.dataset.hauiTool = 'Tùy chỉnh';
			if (label === 'Nhập bằng giọng nói') button.dataset.hauiTool = 'Micro';
		}
	}

	let landing;
	function update() {
		syncThemeSetting();
		improveSidebar();
		if (schoolLogo) {
			for (const image of document.querySelectorAll(logoImages)) image.src = schoolLogo;
			for (const icon of document.querySelectorAll('link[rel="icon"][href$="/static/favicon.png"]')) {
				icon.href = schoolLogo;
			}
		}
		const pane = document.querySelector('#chat-pane');
		document.documentElement.toggleAttribute('data-haui-chat', !!pane);
		improveComposer(pane);
		// Chỉ thêm phần chào trên màn hình chat mới.
		const next = location.pathname === '/' && !pane?.querySelector('#messages-container')
			? pane?.querySelector('[class~="translate-y-6"][class~="py-24"]')
			: null;
		if (landing !== next) {
			landing?.classList.remove('haui-landing');
			landing?.querySelector('.haui-welcome')?.remove();
			landing = next;
		}
		if (!landing) return;
		const modelHeading = landing.querySelector('[class~="w-fit"][class~="px-5"]:has(h2)');
		modelHeading?.classList.toggle('haui-duplicate-model', modelHeading.querySelector('h2')?.textContent.trim() === 'HaUI - Tư vấn tuyển sinh');
		const input = landing.querySelector('#chat-input');
		if (['How can I help you today?', 'Tôi có thể giúp gì cho bạn hôm nay?'].includes(input?.getAttribute('aria-label'))) {
			input.setAttribute('aria-label', 'Nhập câu hỏi tuyển sinh');
		}
		if (landing.querySelector('.haui-welcome')) return;
		const composer = landing.querySelector('#message-input-container');
		if (!composer) return;
		const row = composer.closest('[class~="@md:max-w-3xl"][class~="py-3"]');
		if (!row) return;
		landing.classList.add('haui-landing');
		row.classList.add('haui-composer-row');
		row.before(createWelcome(pane));
	}

	// Gộp các lần cập nhật khi Open WebUI dựng lại giao diện.
	let frame;
	new MutationObserver((changes) => {
		if (frame || changes.every((change) => change.type === 'characterData' &&
			!change.target.parentElement?.closest('#sidebar, .haui-landing h2'))) return;
		frame = requestAnimationFrame(() => {
			frame = null;
			update();
		});
	}).observe(document.documentElement, {
		childList: true,
		subtree: true,
		attributes: true,
		characterData: true,
		attributeFilter: ['src', 'href', 'aria-label']
	});
	new MutationObserver(() => updateThemeLabel()).observe(document.documentElement, {
		attributes: true,
		attributeFilter: ['class']
	});
	window.addEventListener('popstate', update);
	update();
})();
