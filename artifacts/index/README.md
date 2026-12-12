# Portable Qdrant index

Compose looks here for `index-v1.jsonl.gz`. The artifact contains dense and sparse vectors, chunk IDs, citation text, and source and model fingerprints. The bootstrap validates it against the supplied corpus before publication. If it is absent or incompatible, bootstrap can use the compatible local export under `data/processed/` or build the collection from the corpus.
