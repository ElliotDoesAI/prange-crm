"use client";
import { triggerLinksApi, type TriggerLink } from "@/lib/trigger-links";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
function Counts({ link }: { link: TriggerLink }) {
  const state = usePageData({
    cacheKey: "trigger-link-counts/" + link.id,
    fetcher: () => triggerLinksApi.analytics(link.id),
  });
  return (
    <ContentState state={state}>
      {(data) => (
        <section>
          <h3>{link.name}</h3>
          <p>{data.total_clicks} clicks in total</p>
          <table>
            <caption>Daily clicks</caption>
            <tbody>
              {data.series.map((row) => (
                <tr key={row.day}>
                  <th>{row.day}</th>
                  <td>{row.clicks}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </ContentState>
  );
}
export function LinkAnalyticsPanel({
  link,
  onClose,
}: {
  link: TriggerLink | null;
  onClose: () => void;
}) {
  return (
    link && (
      <aside aria-label="Link counts" className="border p-4">
        <button onClick={onClose}>Close</button>
        <Counts key={link.id} link={link} />
      </aside>
    )
  );
}
