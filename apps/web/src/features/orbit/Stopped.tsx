import type { ReactNode } from "react";
import { Command } from "./Command";
import type { Decided, Orbit } from "./types";
import { quoted, textOf, whyOf } from "./words";

interface Props {
  orbit: Orbit;
  busy: boolean;
  /** Starts it with what an admin decided. */
  onStart: (decided: Decided) => void;
}

/** For admins: what stopped orbit, and what to do or to decide. The title of the reason is said above it. */
export function Stopped({ orbit, busy, onStart }: Props) {
  if (orbit.reason === "folder" && orbit.about.made === true)
    return <OwnRepository orbit={orbit} busy={busy} onStart={onStart} />;
  if (orbit.reason === "folder") return <AnotherFolder orbit={orbit} busy={busy} onStart={onStart} />;
  if (orbit.reason === "branches") return <MissingBranches orbit={orbit} busy={busy} onStart={onStart} />;
  const { todo, said } = whyOf(orbit);
  const why = said ? textOf(orbit.about.why) : "";
  if (!why && !todo) return null;
  return (
    <Box>
      {why && <p className="break-words whitespace-pre-line text-fg">{why}</p>}
      {todo && <p>{todo}</p>}
    </Box>
  );
}

const Box = ({ children }: { children: ReactNode }) => (
  <div className="grid gap-2.5 border-t border-line bg-surface-2 px-4 py-3 text-[13px] text-fg-2">{children}</div>
);

const Path = ({ children }: { children: string }) => (
  <code className="font-mono text-xs break-all text-fg">{children}</code>
);

/** Orbit made the repository, or is to go on without the one that was named; `gone`: what it made is not there. */
function OwnRepository({ orbit, busy, onStart }: Props) {
  if (orbit.about.found === true) return <FoundRepository orbit={orbit} busy={busy} onStart={onStart} />;
  const gone = orbit.about.gone === true;
  const was = textOf(orbit.about.was);
  if (gone && was !== textOf(orbit.about.now))
    return (
      <Box>
        <p>
          The team worked on <Path>{was}</Path> before, and orbit has no copy of it. The configuration names no
          repository now. Name that one under Configuration to go on with it, or begin anew with an empty one.
        </p>
        <button type="button" className="btn w-fit" disabled={busy} onClick={() => onStart({ folder: "new" })}>
          Begin anew
        </button>
      </Box>
    );
  return (
    <Box>
      {gone ? (
        <p>
          The repository that orbit made is not in <Path>{textOf(orbit.about.now)}</Path> any more. Its code was only
          there. Put the folder back and go on, or begin anew with an empty one.
        </p>
      ) : (
        <p>
          The team worked on <Path>{textOf(orbit.about.was)}</Path> before. The configuration names no repository now.
          Should orbit go on alone with the code it has of it, or begin anew with an empty repository?
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn" disabled={busy} onClick={() => onStart({ folder: "same" })}>
          {gone ? "It is back, go on" : "Go on with this code"}
        </button>
        <button type="button" className="btn" disabled={busy} onClick={() => onStart({ folder: "new" })}>
          Begin anew
        </button>
      </div>
      <p className="text-xs text-muted">When the team begins anew, what is left of the old one is kept aside.</p>
    </Box>
  );
}

/** One that orbit made is there, and no project is known to be the one it was made for. */
function FoundRepository({ orbit, busy, onStart }: Props) {
  return (
    <Box>
      <p>
        In <Path>{textOf(orbit.about.now)}</Path> is a repository that orbit made before, and its code may be nowhere
        else. Orylunex does not know any more whether this project made it, which happens after a backup was restored.
        Go on with this code, or begin anew?
      </p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn" disabled={busy} onClick={() => onStart({ folder: "same" })}>
          Go on with this code
        </button>
        <button type="button" className="btn" disabled={busy} onClick={() => onStart({ folder: "new" })}>
          Begin anew
        </button>
      </div>
      <p className="text-xs text-muted">When the team begins anew, this repository is kept aside, not deleted.</p>
    </Box>
  );
}

function AnotherFolder({ orbit, busy, onStart }: Props) {
  return (
    <Box>
      <p>
        The team worked on <Path>{textOf(orbit.about.was)}</Path> before. The configuration names{" "}
        <Path>{textOf(orbit.about.now)}</Path> now. Is it the same repository?
      </p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn" disabled={busy} onClick={() => onStart({ folder: "same" })}>
          The same, it was moved
        </button>
        <button type="button" className="btn" disabled={busy} onClick={() => onStart({ folder: "new" })}>
          Another one, begin anew
        </button>
      </div>
      <p className="text-xs text-muted">When the team begins anew, its old copy is kept aside, not deleted.</p>
    </Box>
  );
}

function MissingBranches({ orbit, busy, onStart }: Props) {
  // As the runner wrote it: names of branches, each with its commit.
  const branches = (orbit.about.branches ?? {}) as Record<string, string>;
  const names = Object.keys(branches);
  const copy = quoted(textOf(orbit.about.copy));
  const folder = orbit.about.folder === "same" ? "same" : undefined;
  const task = names.some((name) => name.includes("/task-"));
  return (
    <Box>
      <p>These branches hold work of the team that its copy does not have:</p>
      <ul className="grid gap-0.5">
        {names.map((name) => (
          <li key={name}>
            <Path>{name}</Path>
          </li>
        ))}
      </ul>
      <p>
        If the team worked in a terminal before, its repository still has them. Run this there, then start again. If
        not, that work is gone, and the team can only go on without it.
      </p>
      <Command>{`git push ${copy} 'refs/heads/orylunex/*:refs/heads/orylunex/*'`}</Command>
      {task && (
        <>
          <p>For each task that still has a folder of its own, run this in that folder too:</p>
          <Command>{`git push ${copy} HEAD`}</Command>
        </>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="btn"
          disabled={busy}
          onClick={() => onStart({ without: branches, ...(folder && { folder }) })}
        >
          Go on without them
        </button>
      </div>
    </Box>
  );
}
