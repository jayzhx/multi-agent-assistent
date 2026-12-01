import { Suspense } from "react";
import { OrderList } from "../../../features/orders/order-list";
import { Spinner } from "../../../components/ui";
export default function OrdersPage() {
  return (
    <Suspense fallback={<Spinner label="正在加载订单筛选" />}>
      <OrderList />
    </Suspense>
  );
}
