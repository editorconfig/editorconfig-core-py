"""Filename matching with shell patterns.

fnmatch(FILENAME, PATTERN) matches according to the local convention.
fnmatchcase(FILENAME, PATTERN) always takes case in account.

The functions operate by translating the pattern into a regular
expression.  They cache the compiled regular expressions for speed.

The function translate(PATTERN) returns a regular expression
corresponding to PATTERN.  (It does not compile it.)

Based on code from fnmatch.py file distributed with Python 2.6.

Licensed under PSF License (see LICENSE.PSF file).

Changes to original fnmatch module:
- translate function supports ``*`` and ``**`` similarly to fnmatch C library
"""

import os
import re
from re import Pattern
from typing import Optional


__all__ = ["fnmatch", "fnmatchcase", "translate"]

_cache: dict[str, tuple[Pattern[str], list[tuple[int, int]]]] = {}

LEFT_BRACE = re.compile(
    r"""

    (?<! \\ )           # Not preceded by "\"

    \{                  # "{"

    """, re.VERBOSE
)

RIGHT_BRACE = re.compile(
    r"""

    (?<! \\ )           # Not preceded by "\"

    \}                  # "}"

    """, re.VERBOSE
)

NUMERIC_RANGE = re.compile(
    r"""
    (               # Capture a number
        [+-] ?      # Zero or one "+" or "-" characters
        \d +        # One or more digits
    )

    \.\.            # ".."

    (               # Capture a number
        [+-] ?      # Zero or one "+" or "-" characters
        \d +        # One or more digits
    )
    """, re.VERBOSE
)


def fnmatch(name: str, pat: str) -> bool:
    """Test whether FILENAME matches PATTERN.

    Patterns are Unix shell style:

    - ``*``             matches everything except path separator
    - ``**``            matches everything
    - ``?``             matches any single character
    - ``[seq]``         matches any character in seq
    - ``[!seq]``        matches any char not in seq
    - ``{s1,s2,s3}``    matches any of the strings given (separated by commas)

    An initial period in FILENAME is not special.
    Both FILENAME and PATTERN are first case-normalized
    if the operating system requires it.
    If you don't want this, use fnmatchcase(FILENAME, PATTERN).
    """

    name = os.path.normpath(name).replace(os.sep, "/")
    return fnmatchcase(name, pat)


def cached_translate(pat: str) -> tuple[Pattern[str], list[tuple[int, int]]]:
    if not pat in _cache:
        res, num_groups = translate(pat)
        regex = re.compile(res)
        _cache[pat] = regex, num_groups
    return _cache[pat]


def fnmatchcase(name: str, pat: str) -> bool:
    """Test whether FILENAME matches PATTERN, including case.

    This is a version of fnmatch() which doesn't case-normalize
    its arguments.
    """

    regex, num_groups = cached_translate(pat)
    match = regex.match(name)
    if not match:
        return False
    pattern_matched = True
    for (num, (min_num, max_num)) in zip(match.groups(), num_groups):
        if num[0] == '0' or not (min_num <= int(num) <= max_num):
            pattern_matched = False
            break
    return pattern_matched


def parse_brackets(pat: str, index: int) -> Optional[tuple[str, int]]:
    """Translate the bracket expression that starts just before INDEX.

    Return its regular expression and the index after its closing "]", or
    None if there is no closing "]".
    """

    length = len(pat)
    negation = pat[index:(index + 1)] if pat[index:(index + 1)] in ('!', '^') else ''
    index += len(negation)
    chars: list[tuple[str, bool]] = []  # Each character, and if it is escaped
    # A "]" right after "[" or "[!" does not close the expression
    while index < length and (pat[index] != ']' or not chars):
        is_escaped = pat[index] == '\\' and index + 1 < length
        if is_escaped:
            index += 1
        chars.append((pat[index], is_escaped))
        index += 1
    if index >= length:
        return None
    index += 1

    if ('/', False) in chars:
        # A path separator can't be in a set, so match the text literally
        text = ''.join(char for char, _ in chars)
        return re.escape('[%s%s]' % (negation, text)), index

    members = ''
    pos = 0
    while pos < len(chars):
        low = chars[pos][0]
        if pos + 2 < len(chars) and chars[pos + 1] == ('-', False):
            high = chars[pos + 2][0]
            # A reversed range is empty (and an error in a regular expression)
            if low <= high:
                members += '%s-%s' % (re.escape(low), re.escape(high))
            pos += 3
        else:
            members += re.escape(low)
            pos += 1
    if not members:
        return ('.' if negation else '(?!)'), index
    return '[%s%s]' % ('^' if negation else '', members), index


def find_brackets(pat: str) -> dict[int, tuple[str, int]]:
    """Map the start of each bracket expression to its parse_brackets() result."""

    brackets = {}
    index = 0
    while index < len(pat):
        if pat[index] == '[':
            parsed = parse_brackets(pat, index + 1)
            if parsed is None:
                break  # There is no closing "]" for a later "[" either
            brackets[index] = parsed
            index = parsed[1]
        else:
            index += 2 if pat[index] == '\\' else 1
    return brackets


def translate(pat: str, nested: bool = False) -> tuple[str, list[tuple[int, int]]]:
    """Translate a shell PATTERN to a regular expression.

    There is no way to quote meta-characters.
    """

    index, length = 0, len(pat)  # Current index and length of pattern
    brace_level = 0
    result = ''
    is_escaped = False
    brackets = find_brackets(pat)
    # Braces inside brackets are literal characters
    outside, end = [], 0
    for start, (_, next_index) in brackets.items():
        outside.append(pat[end:start])
        end = next_index
    brace_pat = ' '.join(outside + [pat[end:]])
    matching_braces = (len(LEFT_BRACE.findall(brace_pat)) ==
                       len(RIGHT_BRACE.findall(brace_pat)))
    numeric_groups = []
    while index < length:
        current_char = pat[index]
        index += 1
        if current_char == '*':
            pos = index
            if pos < length and pat[pos] == '*':
                result += '.*'
            else:
                result += '[^/]*'
        elif current_char == '?':
            result += '[^/]'
        elif index - 1 in brackets:
            bracket_result, index = brackets[index - 1]
            result += bracket_result
        elif current_char == '{':
            pos = index
            has_comma = False
            while pos < length and (pat[pos] != '}' or is_escaped):
                if pat[pos] == ',' and not is_escaped:
                    has_comma = True
                    break
                is_escaped = pat[pos] == '\\' and not is_escaped
                pos += 1
            if not has_comma and pos < length:
                num_range = NUMERIC_RANGE.match(pat[index:pos])
                if num_range:
                    numeric_groups.append((int(num_range.group(1)), int(num_range.group(2))))
                    result += r"([+-]?\d+)"
                else:
                    inner_result, inner_groups = translate(pat[index:pos],
                                                           nested=True)
                    result += '\\{%s\\}' % (inner_result,)
                    numeric_groups += inner_groups
                index = pos + 1
            elif matching_braces:
                result += '(?:'
                brace_level += 1
            else:
                result += '\\{'
        elif current_char == ',':
            if brace_level > 0 and not is_escaped:
                result += '|'
            else:
                result += '\\,'
        elif current_char == '}':
            if brace_level > 0 and not is_escaped:
                result += ')'
                brace_level -= 1
            else:
                result += '\\}'
        elif current_char == '/':
            if pat[index:(index + 3)] == "**/":
                result += "(?:/|/.*/)"
                index += 3
            else:
                result += '/'
        elif current_char != '\\':
            result += re.escape(current_char)
        if current_char == '\\':
            if is_escaped:
                result += re.escape(current_char)
            is_escaped = not is_escaped
        else:
            is_escaped = False
    if not nested:
        result = r'(?s)%s\Z' % result
    return result, numeric_groups
