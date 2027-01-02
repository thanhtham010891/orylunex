import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, json, request } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import type { components } from "../../shared/api/schema";
import { SpeechProblem } from "./problem";

export type Speech = components["schemas"]["SpeechOut"];
export type SpokenLanguage = components["schemas"]["SpokenLanguageOut"];

/** The languages that can be used; undefined while speech is off or none is installed. Once there are some, they stay,
 * as what uses them may hold a recording or a text that is not saved. */
export function useInstalledSpeech(): Speech | undefined {
  const { data } = useQuery({ queryKey: keys.speech, queryFn: () => json<Speech>("/api/speech") });
  const [speech, setSpeech] = useState<Speech>();
  if (data?.languages.length && data !== speech) setSpeech(data);
  return speech;
}

async function bytesOf(address: string, signal: AbortSignal) {
  try {
    return await (await request(address, { signal })).arrayBuffer();
  } catch (error) {
    if (error instanceof ApiError && error.status === 404)
      throw new SpeechProblem("Orylunex has changed since this page was opened. Reload the page, then try again.");
    throw error;
  }
}

/** A file of the recognizer. The browser keeps it: only the first time takes long. */
export const speechFile = (name: string, signal: AbortSignal) => bytesOf(`/api/speech/files/${name}`, signal);

/** A file of the web UI itself. */
export const ownFile = bytesOf;
