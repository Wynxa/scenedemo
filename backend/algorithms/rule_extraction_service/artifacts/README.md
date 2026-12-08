# Rule Extraction Service Artifacts

Model weights are excluded from the repository due to size. Restore before
starting the service:

```
artifacts/
├─ best.pt                    # copy from constructionRule:
│                             #   LEBERT-NER-Chinese/construction_candidate_path/full/seed-2026/best.pt
│                             #   SHA-256: 9E535CB14EEF810CC8681A701DEBC77A98E473A9CCEB07E01BF5E790E99A431E
├─ bert_config/
│  ├─ config.json             # committed
│  └─ pytorch_model.bin       # copy from constructionRule/data/pretrain_model/bert-base-chinese/
├─ tokenizer/                 # committed
└─ lexicon_cache/
   ├─ word_vocab.pkl          # copy from constructionRule/LEBERT-NER-Chinese/construction_candidate_path/lexicon_cache/
   └─ trie_tree.pkl           # copy from constructionRule/LEBERT-NER-Chinese/construction_candidate_path/lexicon_cache/
```

Start: `python -m app.api` (port 5100)
