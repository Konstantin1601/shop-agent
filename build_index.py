import json
import os
import re
import requests

# адрес ollama для эмбеддингов
OLLAMA_EMBED_URL = "http://localhost:11434/api/embeddings"
EMBED_MODEL = "nomic-embed-text"

DATA_DIR = "data"
INDEX_PATH = os.path.join(DATA_DIR, "rag_index.json")

# какие файлы индексируем
DOCS = [
    ("rules.md", os.path.join(DATA_DIR, "rules.md")),
    ("courses.md", os.path.join(DATA_DIR, "courses.md"))]


def get_embedding(text):
    # отправляем текст в ollama и получаем вектор
    res = requests.post(
        OLLAMA_EMBED_URL,
        json={"model": EMBED_MODEL, "prompt": text},
        timeout=60)
    res.raise_for_status()
    return res.json()["embedding"]


def split_by_headers(md_text):
    # режем markdown по заголовкам ##
    pattern = re.compile(r"^## (.+)$", re.MULTILINE)
    matches = list(pattern.finditer(md_text))

    if not matches:
        return [("весь файл", md_text.strip())]

    chunks = []
    # текст до первого ## тоже берем
    head = md_text[:matches[0].start()].strip()
    if head:
        chunks.append(("введение", head))

    for i, m in enumerate(matches):
        title = m.group(1).strip()
        start = m.end()
        if i + 1 < len(matches):
            end = matches[i + 1].start()
        else:
            end = len(md_text)
        body = md_text[start:end].strip()
        if body:
            chunks.append((title, body))

    return chunks


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    records = []
    idx = 0

    for source, path in DOCS:
        if not os.path.exists(path):
            print("нет файла", path)
            continue

        with open(path, encoding="utf-8") as f:
            text = f.read()

        chunks = split_by_headers(text)
        print("Файл", source, "- чанков:", len(chunks))

        for title, body in chunks:
            # заголовок тоже кладем в текст, чтобы поиск был точнее
            full_text = title + "\n" + body
            emb = get_embedding(full_text)
            records.append({
                "id": idx,
                "source": source,
                "title": title,
                "text": body,
                "embedding": emb})
            idx += 1
            print("  ", title, "->", len(emb))

    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False)

    print("")
    print("Готово. Всего чанков:", len(records))
    print("Файл:", INDEX_PATH)


if __name__ == "__main__":
    main()