import requests

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "qwen2.5:7b"

def chat_with_llm(messages, tools=None):
    # отправляем запрос в ollama и возвращаем ответ
    data = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.0,
            "num_ctx": 8192}}
    
    # если есть инструменты, добавляем их в запрос
    if tools:
        data["tools"] = tools

    try:
        res = requests.post(OLLAMA_URL, json=data, timeout=120)
        res.raise_for_status()
        return res.json()["message"]
    except requests.exceptions.RequestException as e:
        return {"role": "assistant", "content": f"Ошибка подключения к модели: {str(e)}"}

if __name__ == "__main__":
    print("Проверка связи с Ollama...")
    test_messages = [{"role": "user", "content": "Скажи одно слово: Привет"}]
    response = chat_with_llm(test_messages)
    print(f"Ответ модели: {response['content']}")