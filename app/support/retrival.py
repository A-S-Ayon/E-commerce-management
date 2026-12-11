import httpx

from app.config import Settings

MAX_HITS = 5
MAX_CONTEXT = 4000


def render_hits(data: object) -> str:
    if not isinstance(data, list):
        raise ValueError("Policy results must be a list")
    passages = []
    seen = set()
    for hit in data[:MAX_HITS]:
        if not isinstance(hit, dict) or not isinstance(hit.get("content"), str):
            continue
        content = hit["content"].strip()[:MAX_CONTEXT]
        if not content or content in seen:
            continue
        seen.add(content)
        metadata = hit.get("metadata")
        name = metadata.get("filename") if isinstance(metadata, dict) else None
        if not isinstance(name, str):
            name = hit.get("filename")
        if isinstance(name, str) and name.strip():
            title = " ".join(name.split())[:100]
            content = f"Source: {title}\n{content}"
        passages.append(content)
    if data and not passages:
        raise ValueError("Policy results contain no readable passages")
    return "\n\n".join(passages)[:MAX_CONTEXT] or "No matching store policy was found."


def make_retriever(settings: Settings):
    if not settings.SUPPORT_RETRIEVAL_URL and not settings.SUPPORT_RETRIEVAL_KEY:
        return None
    key = settings.SUPPORT_RETRIEVAL_KEY
    url = httpx.URL(settings.SUPPORT_RETRIEVAL_URL or "")
    if url.scheme != "https" or not url.host or url.userinfo or url.query or url.fragment:
        raise ValueError("Policy lookup requires an HTTPS project URL")
    if not key or not key.get_secret_value().strip() or not settings.COHERE_API_KEY:
        raise ValueError("Policy lookup requires separate retrieval and Cohere keys")
    rpc_url = url.copy_with(path=url.path.rstrip("/") + "/rest/v1/rpc/match_documents")

    async def retrieve(query: str) -> str:
        async with httpx.AsyncClient(timeout=5.0) as client:
            embedding = await client.post(
                "https://api.cohere.com/v2/embed",
                headers={"Authorization": f"Bearer {settings.COHERE_API_KEY.get_secret_value()}"},
                json={
                    "texts": [query],
                    "model": "embed-english-v3.0",
                    "input_type": "search_query",
                    "embedding_types": ["float"],
                },
            )
            embedding.raise_for_status()
            vector = embedding.json()["embeddings"]["float"][0]
            response = await client.post(
                rpc_url,
                headers={"apikey": key.get_secret_value()},
                json={"query_embedding": vector, "match_count": MAX_HITS},
            )
            response.raise_for_status()
        return render_hits(response.json())

    return retrieve
