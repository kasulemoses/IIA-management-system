export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="relative isolate flex min-h-[calc(100vh-4rem)] items-start justify-center px-4 py-12 sm:py-20">
      <div
        aria-hidden
        className="absolute inset-x-0 top-0 -z-10 h-80 bg-[radial-gradient(40rem_16rem_at_50%_0%,var(--color-brand-100),transparent_70%)]"
      />
      <div className="w-full max-w-md">{children}</div>
    </div>
  );
}
