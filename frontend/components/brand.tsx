import Image from "next/image";
import packageInfo from "../package.json";

export function Brand() {
  return (
    <span className="brand-lockup">
      <Image className="brand-logo" src="/brand-mark.png" width={44} height={44} alt="" unoptimized />
      <span className="brand-copy">
        <span className="brand-heading">
          <strong className="brand-name">行序</strong>
          <span className="brand-version">v{packageInfo.version}</span>
        </span>
        <span className="brand-description">出行服务平台</span>
      </span>
    </span>
  );
}
