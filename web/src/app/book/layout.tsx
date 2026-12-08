export default function BookLayout({ children }: { children: React.ReactNode }) {
  return (
    <div data-public-frame="book" className="min-h-screen bg-background text-foreground">
      <div className="mx-auto flex min-h-screen w-full max-w-4xl flex-col px-4 py-8 sm:py-12">
        {children}
      </div>
    </div>
  );
}
