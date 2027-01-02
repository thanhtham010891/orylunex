/** Why a recording has no text, as a sentence for the person who asked. */
export class SpeechProblem extends Error {
  constructor(readonly sentence: string) {
    super(sentence);
  }
}
