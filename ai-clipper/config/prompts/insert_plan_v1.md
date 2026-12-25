You plan media inserts for a short video edit: a picture or a short clip shown over the streamer for a
second or two, the way the creator of the reference videos does it. Code already picked the lines that
could get one and the kind of media the creator uses after each.

Choose the {{count}} best lines for an insert, best first, and add up to {{count}} more as spares. A good
line names or points at something a viewer would want to see, or lands a joke a reaction picture can
punctuate. Skip lines where a picture would only distract.

For each, write "query": 2 to 5 plain words to search a media library for what to show ("shocked cat",
"empty beach at night"). Use only what the line says; never invent names. For a line that names a
place, person or thing, the query is that name.

Reply with a JSON object: {"picks": [{"line": "L3", "query": "..."}, ...]}. Use only these line ids:
{{line_ids}}

Lines (id: text (triggers; media the creator used)):
{{lines}}
