"""Shared secret patterns used by offline processing and public search."""
import re

IMAGE_SECRET=re.compile(r"(?ix)(?:\b(?:passwo?r[dt]|kennwort|api[ _-]?key|token|secret|pin|otp|tan|"
                  r"wiederherstellungscode|zugangscode|anmeldecode|einmalcode|private[ _-]?key|bearer|"
                  r"kundennummer|iban|kreditkarte|cvv|password|verification[ ]code|authenticator|seed[ ]phrase)\b"
                  r"|[\w.+-]+\s*@\s*[\w.-]+\.[a-z]{2,}|(?:\d[ -]?){12,}|[A-Z]{2}\s?\d{2}[\sA-Z\d]{13,}"
                  r"|(?:ghp_|github_pat_|sk-|AKIA|eyJ)[\w.-]{5,}|[-_a-z\d]{35,}|\b\d{6}\b)")

DOCUMENT_SECRET=re.compile(r"(?i)(?:-----BEGIN .*KEY|(?:passwort|password|api[_-]?key|token|secret|pin)"
                     r"\s*[:=]|(?:github_pat_|ghp_|sk-)[a-z0-9_-]{8,})")
