// getRandomValues also works on plain http pages, where randomUUID does not exist.
export const newTransactionId = (): string => {
  const bytes = crypto.getRandomValues(new Uint8Array(8));
  return `TX-${Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('').toUpperCase()}`;
};

export const currentTimestamp = (): string => `${new Date().toISOString().substring(0, 19)}Z`;
