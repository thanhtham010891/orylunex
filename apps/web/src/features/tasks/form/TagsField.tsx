import { useRef } from "react";
import { LIMITS } from "../../../shared/api/limits";
import { Field } from "../../../shared/ui/FormFields";
import { useTags } from "../api";
import { TagChip } from "../Chips";
import { TagSuggestions } from "./TagSuggestions";

interface Props {
  /** What the user typed, e.g. "work, urgent". */
  text: string;
  /** The parsed tags, shown as chips. */
  tags: string[];
  error?: string;
  onChange: (text: string) => void;
}

/**
 * The tags of a task or a schedule, typed separated by commas. While a tag is being typed, the tags in use that start
 * like it are offered.
 */
export function TagsField({ text, tags, error, onChange }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const inUse = useTags().data ?? [];

  return (
    <>
      <Field id="tags" label="Tags" error={error} hint={`Separate tags with commas. Up to ${LIMITS.tags}, no spaces.`}>
        <input
          ref={input}
          id="tags"
          className="input"
          autoComplete="off"
          placeholder="work, urgent"
          aria-invalid={!!error}
          aria-describedby={error ? "tags-error" : undefined}
          value={text}
          onChange={(e) => onChange(e.target.value)}
        />
        <TagSuggestions text={text} offer={inUse} label="Tags in use" input={input} onChange={onChange} />
      </Field>
      {tags.length > 0 && (
        <div className="flex flex-wrap gap-1.5 overflow-hidden" aria-hidden="true">
          {tags.map((t) => (
            <TagChip key={t} tag={t} />
          ))}
        </div>
      )}
    </>
  );
}
