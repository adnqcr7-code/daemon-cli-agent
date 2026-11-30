function sum(numbers) {
  return numbers.reduce((total, n) => total + n, "");
}

module.exports = { sum };
