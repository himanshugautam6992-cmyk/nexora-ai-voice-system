from pathlib import Path
from pypdf import PdfReader
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct
from fastembed import TextEmbedding

DB_PATH = "./qdrant_db"
DOCS_DIR = "./docs"
COLLECTION_NAME = "business_knowledge"

embed_model = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")

def load_documents() -> list[str]:
    chunks = []
    docs_path = Path(DOCS_DIR)
    if not docs_path.exists():
        docs_path.mkdir(parents=True)
        return chunks

    for file in docs_path.iterdir():
        text = ""
        if file.suffix.lower() == ".txt":
            text = file.read_text(encoding="utf-8")
        elif file.suffix.lower() == ".pdf":
            reader = PdfReader(str(file))
            for page in reader.pages:
                text += (page.extract_text() or "") + "\n"

        for para in text.split("\n\n"):
            clean_para = para.strip()
            if len(clean_para) > 20:
                chunks.append(clean_para)
    return chunks

def build_knowledge_base():
    print("Building Knowledge Base...")
    client = QdrantClient(path=DB_PATH)
    chunks = load_documents()

    if not chunks:
        print("Koi documents nahi mile 'docs/' folder mein.")
        return

    embeddings = list(embed_model.embed(chunks))
    vector_size = len(embeddings[0])

    if client.collection_exists(COLLECTION_NAME):
        client.delete_collection(COLLECTION_NAME)

    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
    )

    points = [
        PointStruct(id=idx, vector=emb.tolist(), payload={"text": chunk})
        for idx, (chunk, emb) in enumerate(zip(chunks, embeddings))
    ]
    client.upsert(collection_name=COLLECTION_NAME, points=points)
    print(f"Success! {len(chunks)} knowledge chunks indexed ho gaye hain.")

def search_knowledge(query: str, top_k: int = 2) -> str:
    client = QdrantClient(path=DB_PATH)
    if not client.collection_exists(COLLECTION_NAME):
        return "Knowledge base abhi empty hai."

    query_vector = list(embed_model.embed([query]))[0].tolist()
    results = client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector,
        limit=top_k,
    ).points

    if not results:
        return "Is sawal se judi koi specific jankari documents mein nahi mili."

    return "\n".join([hit.payload["text"] for hit in results])

if __name__ == "__main__":
    build_knowledge_base()
