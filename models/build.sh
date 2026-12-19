#!/bin/bash

# Kiểm tra Ollama trước khi tải và tạo model.
echo "🚀 Đang kiểm tra Ollama service..."
ollama list > /dev/null 2>&1
if [ $? -ne 0 ]; then
    echo "❌ Ollama chưa được khởi chạy. Vui lòng bật Ollama trước!"
    exit 1
fi

echo "📦 Đang tải Base Model..."
# Tải model hội thoại và model tạo vector cho tài liệu.
ollama pull qwen2.5:1.5b
ollama pull nomic-embed-text

echo "🛠️ Đang build Custom Model cho dự án..."
# Tạo model HaUI từ model nền và cấu hình trong Modelfile.
ollama create haui-chatbot -f ./models/Modelfile

echo "✅ Đã build thành công model 'haui-chatbot'!"
