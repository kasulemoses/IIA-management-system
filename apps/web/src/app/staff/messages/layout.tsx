import { Suspense } from "react";

import { MessagesTabs, MessagesTabsView } from "./messages-tabs";

export default function MessagesLayout({ children }: LayoutProps<"/staff/messages">) {
  return (
    <>
      <Suspense fallback={<MessagesTabsView pathname={null} />}>
        <MessagesTabs />
      </Suspense>
      {children}
    </>
  );
}
