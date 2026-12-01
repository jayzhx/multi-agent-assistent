import { Spinner } from "../../components/ui";
export default function Loading() {
  return (
    <div className="loading-panel">
      <Spinner label="正在加载页面" />
    </div>
  );
}
