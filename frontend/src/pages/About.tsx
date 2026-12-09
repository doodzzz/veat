import { useVersion } from "../components/Layout";
import { Card, PageHead } from "../components/ui";

export default function About() {
  const version = useVersion();
  return (
    <div className="page">
      <PageHead title="About" />
      <div className="about-card">
        <Card>
          <div className="about">
            {/* Shown at its own size (96 x 96), never scaled. */}
            <img className="about-img" src="/AA2.png" width={96} height={96} alt="(Abdullah)²" />
            <div>
              <h2 className="about-title">VEAT {version && <span className="ver">{version}</span>}</h2>
              <p className="about-credit">VEAT is Designed and Maintained by (Abdullah)<sup>2</sup></p>
              <p className="muted small">
                The Virtual Estate Analysis Tool: analyses vSphere estates from RVTools and VEAT Collector exports.{" "}
                <a href="/LICENSES.txt" target="_blank" rel="noopener">Third-party licences</a>
              </p>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
