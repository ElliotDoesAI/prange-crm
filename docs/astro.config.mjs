import { defineConfig } from "astro/config";
import starlight from "@astrojs/starlight";

const title = (process.env.APP_NAME || "").trim() || "CRM";

export default defineConfig({
  integrations: [starlight({
    title,
    customCss: ["./src/styles/custom.css"],
    sidebar: [
      { label: "Getting started", autogenerate: { directory: "getting-started" } },
      { label: "Guides", autogenerate: { directory: "guides" } },
      { label: "Platform", autogenerate: { directory: "platform" } },
      { label: "API", autogenerate: { directory: "api" } },
    ],
  })],
});
