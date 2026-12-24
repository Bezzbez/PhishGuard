const format = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });

export const formatTime = (iso: string) => format.format(new Date(iso));
