import { Link } from "react-router-dom";

import { ModeTabLabel, ModeTabs } from "../components/ModeTabs";

export default function HomeComplexPage() {
  return (
    <main className="page">
      <div className="nearby-intro">
        <h1 className="sr-only">우리 단지</h1>
        <ModeTabs
          current="home"
          links={{
            nearby: (
              <Link to="/" className="mode-tab press">
                <ModeTabLabel mode="nearby" />
              </Link>
            ),
            highway: (
              <Link to="/highways" className="mode-tab press">
                <ModeTabLabel mode="highway" />
              </Link>
            ),
          }}
        />
      </div>
    </main>
  );
}
