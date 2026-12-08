export const SALES_TABS = ["Pipeline", "Quotes", "Jobs", "Invoices", "Price book"].map(label => ({label, href:"/dashboard/"+label.toLowerCase().replace(" ", "-")}));
export const MARKETING_TABS = ["Ads","Social","Forms","Funnels"].map(label => ({label, href:"/dashboard/"+label.toLowerCase()}));
export const AUTOMATION_TABS = [{label:"Automation", href:"/dashboard/automation"}];
export const REPORTS_TABS = [{label:"Reports", href:"/dashboard/reports"}];
