import type { Metadata } from "next";
import { ProfilePage } from "../../../features/profile/profile-page";

export const metadata: Metadata = { title: "个人信息" };

export default function AdminProfilePage() {
  return <ProfilePage />;
}
