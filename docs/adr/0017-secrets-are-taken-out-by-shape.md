# 17. Keys, card numbers and passwords are taken out by their shape before anything is sent

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

People paste keys and read card numbers aloud, and neither belongs in a search or in memory. A pattern that is too
wide removes ordinary text: a date has eight digits, and a program can have names that start like a key.

## Decision

Simple patterns remove what has the shape of a secret from a question before it is searched, and from a turn before it
is saved where the package offers that. A phone number needs nine digits or a leading plus sign, so a date is kept. A
card number must begin with a digit that the card networks use, and the expiry date and code said straight after it go
too. An Alexein key is only removed at its exact length with a capital letter or digit in it, so names that share its
prefix are kept. This is a backstop: the application still decides what it sends.

## Where it applies

### `integrations/livekit/src/alexein_livekit/_capture.py`

- `_CARD_FIRST = frozenset("23456")`: Card numbers begin with 2 to 6 (Mastercard, Amex, Visa, Discover, JCB, UnionPay).
- `_AFTER = 8`: Read straight after a card: an expiry (4 digits) and a security code (3 or 4).

### `python/src/alexein/_gate.py`

- `_SECRET = "[secret]"`: Secrets, by their shape: never sent as a search. Simple patterns, as a backstop.
- `if len(digits) <= 15 and (len(digits) >= 9 or found.group().startswith("+")):`: Nine digits at least, or a leading +: a date (2026-10-01) has eight.

### `python/tests/test_wrap.py`

- `KEPT_NAMES = (`: Names in our keys' prefixes, kept: a key is exactly 43 characters after it, one a capital or a digit, with no key character on either side.

### `typescript/src/wrap/gate.ts`

- `const SECRETS: [RegExp, string][] = [`: Secrets, by their shape: never sent as a search. Simple patterns, as a backstop.
- `if (digits.length <= 15 && (digits.length >= 9 || found.startsWith("+"))) return "[phone n`: Nine digits at least, or a leading +: a date (2026-10-01) has eight.

### `typescript/test/wrap.test.ts`

- `const KEPT_NAMES = [`: Names in our keys' prefixes, kept: a key is exactly 43 characters after it, one a capital or a digit, with no key character on either side.
