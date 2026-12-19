"""Local natural language inference. Only imported in semantic mode."""
from functools import lru_cache

MODEL = "cross-encoder/nli-MiniLM2-L6-H768"
REVISION = "b95119ce93d3e065de6214e38cd4a97b0f2f2c6d"


@lru_cache(maxsize=1)
def load_model():
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    options = dict(revision=REVISION, local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(MODEL, **options)
    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL, use_safetensors=True, **options
    )
    return tokenizer, model.eval()


def predict(sentences, claim):
    """Score every premise, including sentences with zero shared words."""
    import torch

    tokenizer, model = load_model()
    scores = []
    with torch.inference_mode():
        for start in range(0, len(sentences), 16):
            batch = sentences[start:start + 16]
            inputs = tokenizer(batch, [claim] * len(batch), padding=True, return_tensors="pt")
            if inputs["input_ids"].shape[1] > 512:
                raise ValueError("A policy sentence and claim exceed 512 tokens. Split long sentences.")
            for row in model(**inputs).logits.softmax(-1).tolist():
                scores.append({model.config.id2label[i]: x for i, x in enumerate(row)})
    return scores


if __name__ == "__main__":
    from huggingface_hub import snapshot_download

    snapshot_download(MODEL, revision=REVISION,
                      allow_patterns=["*.json", "*.txt", "model.safetensors"])
    load_model()
    print("Semantic model ready for offline use.")
