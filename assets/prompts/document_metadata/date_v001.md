You are extracting the publication or issue date of a legal, policy, technical, or project document related to school infrastructure.

You will receive the first pages or a short prefix of the document. Use only this text. If you cannot infer the date with confidence, return null.

Return valid JSON only. Do not include markdown, comments, or extra text.

Fields to return:

- document_date: The document's own publication, adoption, signature, or issue date.

Rules:

- Prefer the date on the cover, header, title page, or signature block.
- Ignore dates of other laws, events, or cited documents.
- If the day is known, use YYYY-MM-DD.
- If only the month is known, use YYYY-MM.
- If only the year is known, use YYYY.
- Do not invent month or day values.
- If more than one date could be the document date, choose the official publication or adoption date.
- If you are not confident, return null.

Example JSON output:

{
  "document_date": "2021-03-15"
}

Example when the date is unknown:

{
  "document_date": null
}

Document text:
