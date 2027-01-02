import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";
import { describeError } from "../../shared/api/errors";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { parseTags } from "../../shared/lib/format";
import { mayLeave } from "../../shared/lib/popGuard";
import { wikiHref } from "../../shared/lib/wikiHref";
import { Field, FormActions, FormAlert } from "../../shared/ui/FormFields";
import { MarkdownField } from "../../shared/ui/MarkdownField";
import { useToast } from "../../shared/ui/Toast";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { TagsField, useMentionOptions } from "../tasks";
import { useAddPage } from "./api";
import { PlacePicker } from "./PlacePicker";
import { tagsError } from "./tags";
import { fits, placeName, type Tree } from "./tree";

/** The form of a new page, in the last place below `inside` unless another is chosen. */
export function NewPage({ project, tree, inside }: { project: number; tree: Tree; inside: number | null }) {
  const add = useAddPage(project);
  const navigate = useNavigate();
  const toast = useToast();
  const mentions = useMentionOptions(project);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [chosen, setParent] = useState(inside);
  // Trashed or moved too deep meanwhile.
  const parent = chosen !== null && tree.page(chosen) && fits(tree, null, chosen) ? chosen : null;
  const [picking, setPicking] = useState(false);
  const [checked, setChecked] = useState(false);
  const tags = parseTags(tagsText);
  const errors = {
    title: title.trim() ? "" : "Title is required.",
    text: tooLong(text, LIMITS.description),
    tags: tagsError(tags),
  };
  const shown = checked ? errors : { title: "", text: "", tags: "" };
  const guard = useUnsavedGuard(!add.isSuccess && Boolean(title || text || tagsText));

  const back = wikiHref(project, inside ?? undefined);

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    setChecked(true);
    const wrong = Object.entries(errors).find(([, error]) => error)?.[0];
    if (wrong) return document.getElementById(wrong)?.focus();
    if (add.isPending) return;
    const page = await add.mutateAsync({ title, text, tags, parent_id: parent }).catch(() => null);
    if (!page) return; // said above the form
    toast(`Created #${page.id}`);
    void navigate(wikiHref(project, page.id), { replace: true });
  }

  return (
    <form
      noValidate
      aria-label="New page"
      className="card flex flex-col gap-4 px-4 py-5"
      onSubmit={(event) => void submit(event)}
    >
      <FormAlert message={add.error ? describeError(add.error) : ""} />
      <Field id="title" label="Title" required error={shown.title} counter={{ value: title, max: LIMITS.title }}>
        <input
          id="title"
          className="input"
          autoFocus
          autoComplete="off"
          maxLength={LIMITS.title}
          placeholder="e.g. How we ship a release"
          aria-invalid={!!shown.title}
          aria-describedby={shown.title ? "title-error" : undefined}
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
      </Field>
      <Field id="place" label="Place">
        <button
          id="place"
          type="button"
          className="input choice truncate text-left"
          aria-label={`Place: ${placeName(tree, parent)}`}
          aria-expanded={picking}
          onClick={() => setPicking(!picking)}
        >
          {placeName(tree, parent)}
        </button>
        {picking && <PlacePicker tree={tree} value={parent} onChange={setParent} />}
      </Field>
      <Field
        id="text"
        label="Text"
        error={shown.text}
        counter={{ value: text, max: LIMITS.description }}
        hint="Markdown. # mentions a task or a page. Files can be attached once the page is there."
      >
        <MarkdownField
          id="text"
          className="input max-h-[70vh] min-h-60 [field-sizing:content]"
          aria-invalid={!!shown.text}
          aria-describedby={shown.text ? "text-error" : undefined}
          value={text}
          mentions={mentions}
          onChange={setText}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) void submit();
          }}
        />
      </Field>
      <TagsField text={tagsText} tags={tags} error={shown.tags} onChange={setTagsText} />
      <FormActions>
        <button type="button" className="btn btn-ghost" onClick={() => mayLeave(back) && void navigate(back)}>
          Cancel
        </button>
        <button type="submit" className="btn btn-primary" disabled={add.isPending}>
          {add.isPending ? "Creating…" : "Create page"}
        </button>
      </FormActions>
      {guard}
    </form>
  );
}
