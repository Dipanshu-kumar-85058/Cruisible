// Generates a small, deterministic sales dataset so people can try the app instantly.
export function makeSampleFile() {
  let seed = 42;
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) % 4294967296;
    return seed / 4294967296;
  };
  const pick = (arr) => arr[Math.floor(rand() * arr.length)];

  const regions = ["North", "South", "East", "West"];
  const products = [
    ["Laptop", "Electronics", 950],
    ["Headphones", "Electronics", 120],
    ["Desk Chair", "Furniture", 210],
    ["Standing Desk", "Furniture", 480],
    ["Notebook Pack", "Stationery", 14],
    ["Pen Set", "Stationery", 9],
  ];

  const rows = ["order_id,order_date,region,product,category,units,unit_price,revenue"];
  for (let i = 1; i <= 240; i++) {
    const month = 1 + Math.floor(rand() * 12);
    const day = 1 + Math.floor(rand() * 28);
    const [product, category, price] = pick(products);
    const units = 1 + Math.floor(rand() * 9);
    const unitPrice = Math.round(price * (0.9 + rand() * 0.2) * 100) / 100;
    const date = `2024-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    rows.push([1000 + i, date, pick(regions), product, category, units, unitPrice, Math.round(units * unitPrice * 100) / 100].join(","));
  }
  return new File([rows.join("\n")], "sample_sales.csv", { type: "text/csv" });
}
