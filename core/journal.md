# Journal

A `rejected` generation did not win both comparisons. It need not have lost both. In particular, if a goal says “shorten the prompt” and the visible reviewer prefers the shorter version, that need not be a logging error: the other ordering could have gone the other way. The history formatter keeps only the first 300 characters of the review or error on unsuccessful rounds.

A useful experiment, once a split decision actually appears: render a sample history with one long first review and a dissenting second review. Can the next generation tell which objection it should address without adding more text to its prompt? There are no past rounds in this seed, so this is a question, not an observed failure.
