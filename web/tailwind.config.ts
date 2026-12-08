import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        border: "var(--border)",
        input: "var(--input)",

        ring: "var(--accent-text, var(--ring))",
        background: "var(--background)",
        foreground: "var(--foreground)",
        "accent-text": "var(--accent-text, var(--primary))",
        "accent-hover": "var(--accent-hover)",
        "accent-ring": "var(--accent-ring)",
        faint: "var(--faint)",
        "rule-strong": "var(--rule-strong)",
        "panel-2": "var(--panel-2)",
        "panel-3": "var(--panel-3)",
        "field-hover": "var(--field-border-hover)",
        success: "var(--success-text)",
        "success-bg": "var(--success-bg)",
        "success-border": "var(--success-border)",
        "success-text": "var(--success-text)",
        warning: "var(--warning-text)",
        "warning-bg": "var(--warning-bg)",
        "warning-border": "var(--warning-border)",
        "warning-text": "var(--warning-text)",
        "switch-thumb": "#fafafa",
        "warning-ink": "#211707",
        "warning-control": "#451A03",
        "warning-control-hover": "#2C1002",
        "warning-label": "#FFFBEB",
        primary: {
          DEFAULT: "var(--primary)",
          foreground: "var(--primary-foreground)",
        },
        secondary: {
          DEFAULT: "var(--secondary)",
          foreground: "var(--secondary-foreground)",
        },
        destructive: {
          DEFAULT: "var(--destructive)",
          foreground: "var(--destructive-foreground)",
        },
        muted: {
          DEFAULT: "var(--muted)",
          foreground: "var(--muted-foreground)",
        },
        accent: {
          DEFAULT: "var(--accent)",
          foreground: "var(--accent-foreground)",
        },
        popover: {
          DEFAULT: "var(--popover)",
          foreground: "var(--popover-foreground)",
        },
        card: {
          DEFAULT: "var(--card)",
          foreground: "var(--card-foreground)",
        },
        sidebar: {
          DEFAULT: "var(--sidebar)",
          foreground: "var(--sidebar-foreground)",
          primary: "var(--sidebar-primary)",
          "primary-foreground": "var(--sidebar-primary-foreground)",
          accent: "var(--sidebar-accent)",
          "accent-foreground": "var(--sidebar-accent-foreground)",
          border: "var(--sidebar-border)",
          ring: "var(--accent-text-dark, var(--sidebar-ring))",
        },
        chart: {
          "1": "var(--chart-1)",
          "2": "var(--chart-2)",
          "3": "var(--chart-3)",
          "4": "var(--chart-4)",
          "5": "var(--chart-5)",
        },
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
      },
      boxShadow: {

        "elevation-1": "0 1px 2px 0 rgb(15 23 42 / 0.04), 0 1px 3px 0 rgb(15 23 42 / 0.06)",
        "elevation-2": "0 8px 24px -8px rgb(15 23 42 / 0.16), 0 2px 8px -4px rgb(15 23 42 / 0.08)",
      },
      fontFamily: {

        sans: ["var(--font-sans)", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        serif: ["Georgia", "Times New Roman", "serif"],
      },
    },
  },
  plugins: [],
};

export default config;
