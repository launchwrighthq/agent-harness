# Convert an old hand-written HTML spec

`ah` below means the command that [SKILL.md](SKILL.md) names.

Convert only a page with no mockup. A page with a mockup stays HTML.

1. Write the Markdown source beside the page, from the page text. Keep every heading, table, list
   and decision ID.
2. Save each inline image and each inline `<svg>` as a file in `assets/`, and link it.
3. Render the Markdown. The page goes to the page folder, so it never overwrites the original.
4. Compare the words: `ah spec verify <old.html> <new.md>`. It renders the Markdown, lists each
   word of the old page that the new page lost, and exits 1 on a loss. A word that only the
   Markdown has is listed and does not fail.
5. Delete the old page only when the user allows it, in a separate change. The old page can come
   back from history: `git show <rev>:<path>`.

A word-for-word match proves the text and nothing else. A lost callout or a diagram that lost its
line breaks still keeps every word, so check the shape on the rendered page.
