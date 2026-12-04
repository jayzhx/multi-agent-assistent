import type { Metadata } from "next";
import { ProfilePage } from "../../../features/profile/profile-page";

export const metadata: Metadata = { title: "个人信息 · 行序" };

export default function UserProfilePage() {
  return <div className="content-page"><ProfilePage /></div>;
}
