# How transformers work

Self-attention lets every token weigh every other token. Queries, keys and values are linear projections of the input, and the scores are divided by the square root of the key dimension to keep gradients stable. Multiple heads learn different relations. Because attention ignores order, positional encodings are added. Attention costs grow with the square of the sequence length, which is why long contexts are expensive.
