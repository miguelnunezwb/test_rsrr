import { importNigerReport } from "./neReport.ts";

const country = process.argv[2] || "NE";
const result = importNigerReport(country);
console.log(`Imported report ${result.reportId}.`);
