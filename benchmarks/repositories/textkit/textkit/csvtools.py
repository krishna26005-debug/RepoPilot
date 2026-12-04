"""Minimal CSV row parsing with quoted fields."""

from typing import List


def parse_row(line: str, delimiter: str = ",") -> List[str]:
    fields, current, in_quotes, i = [], [], False, 0
    while i < len(line):
        ch = line[i]
        if in_quotes:
            if ch == '"' and i + 1 < len(line) and line[i + 1] == '"':
                current.append('"')
                i += 1
            elif ch == '"':
                in_quotes = False
            else:
                current.append(ch)
        elif ch == '"':
            in_quotes = True
        elif ch == delimiter:
            fields.append("".join(current))
            current = []
        else:
            current.append(ch)
        i += 1
    fields.append("".join(current))
    return fields


def parse_csv(text: str, delimiter: str = ",") -> List[List[str]]:
    return [parse_row(line, delimiter) for line in text.splitlines() if line.strip()]
