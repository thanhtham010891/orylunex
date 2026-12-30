const RULES = [
  "## Rules by tag",
  "",
  "- `research`: find out only, change no code. Write the answer on the task, with where each part comes from.",
  "- `coding`: write the code with its tests. Someone who did not write it reviews it and tries it, and says on the task" +
    " what they ran and saw, before it goes to the PM.",
  "- `testing`: try the finished work of a milestone together, as a user would. Say what you ran, what you saw, and what" +
    " you could not run.",
  "- `writing`: write in the voice of the brand, with the text on the task. The PM asks the people to agree before it" +
    " finishes the task.",
  "",
].join("\n");

/** What to write at the end of a project's description so that it has rules by tag, as examples to change; null when it
 * has that section. The agents read the rules there (assistant/session_texts.py). */
export function rulesByTag(description: string): string | null {
  if (/^ {0,3}#{1,6}[ \t]+rules by tag[ \t#:]*$/im.test(description)) return null;
  // The heading begins its line, after an empty one.
  if (!description || /\n[ \t]*\n$/.test(description)) return RULES;
  return (description.endsWith("\n") ? "\n" : "\n\n") + RULES;
}
