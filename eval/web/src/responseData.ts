/** Eval's HTTP error middleware throws before a response reaches callers. */
export async function responseData<T>(request: Promise<{ data?: T }>): Promise<T> {
  const { data } = await request;
  if (data === undefined) throw new Error('The server returned an empty response. Please retry.');
  return data;
}
