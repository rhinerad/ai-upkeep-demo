"""The two office jobs the harness watches. Each one exposes the same small interface:

NAME, LABEL, ITEM            names for files, people, and one item ("email", "document")
load(split)                  the frozen rows of a data split
make_program(instructions)   the DSPy program, given the prompt text
predict(program, row)        one answer, scored against the answer key -> dict
summarize(records)           the scores for a whole run -> dict
METRICS                      metric key -> (plain-English label, unit, higher_is_better)
"""
from . import docs, email

TASKS = {email.NAME: email, docs.NAME: docs}
