import { useRetention } from "./originals-api";

/** What happens to an uploaded email. Says so only when the server has confirmed it. */
export function RetentionNote() {
  const { data, isError } = useRetention();
  if (isError) {
    return <>Could not check whether the server keeps the email after the analysis.</>;
  }
  if (!data) return <>Checking what happens to the email after the analysis…</>;
  if (data.original_days === 0) {
    return (
      <>
        The email is deleted after the analysis: only the result and short excerpts are saved, and
        other analysts can read them.
      </>
    );
  }
  const days = data.original_days === 1 ? "1 day" : `${data.original_days} days`;
  return (
    <>
      The complete email, with its attachments, is kept for up to {days}. Analysts can examine it
      again, but nobody can download it. The result and short excerpts are saved too, and other
      analysts can read them.
    </>
  );
}
