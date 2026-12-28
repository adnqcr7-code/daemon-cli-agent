function parseQuery(queryString) {
  const result = {};
  for (const pair of queryString.split("&")) {
    if (!pair) continue;
    const [key, value] = pair.split("=");
    result[key] = value;
  }
  return result;
}

module.exports = { parseQuery };
