import { Link } from 'react-router-dom';
import { ArrowRight, Gem, Heart, Sparkles } from 'lucide-react';
import './about.css';

const stages = [
  [Sparkles, 'Imagine', 'Every design begins with an idea, a feeling, a color or a little spark of inspiration.'],
  [Gem, 'Create', 'Beads, charms and carefully considered details come together to form something personal.'],
  [Heart, 'Treasure', 'A little creation becomes something you can wear, gift and make part of your story.'],
];

const styles = [
  ['Romantic', '/image1.jpg', 736, 920, 'Pink and clear beaded bracelets with butterfly charms on silk'],
  ['Bold', '/image11.jpg', 1024, 1536, 'Dark beads and pearls on midnight blue fabric dotted with stars'],
  ['Elegant', '/image8.jpg', 1350, 1800, 'Pastel pearl bracelets resting on a white shell'],
  ['Minimal', '/image10.jpg', 1024, 1365, 'A delicate butterfly necklace on blush satin'],
];

function Butterfly() {
  return (
    <svg className="about-butterfly" viewBox="0 0 100 86" fill="none" stroke="currentColor"
      strokeWidth="1.25" strokeLinecap="round" aria-hidden="true">
      <path d="M50 44C29 6 5 -6 5 20C5 39 17 48 49 47C8 44 13 79 31 75C41 73 47 58 50 47
        C53 58 59 73 69 75C87 79 92 44 51 47C83 48 95 39 95 20C95 -6 71 6 50 44Z" />
      <path d="M50 55V39M50 39Q48 29 39 24M50 39Q52 29 61 24M16 18Q39 35 47 46M84 18Q61 35 53 46" />
    </svg>
  );
}

function StoryHero() {
  return (
    <section className="container-custom about-split about-hero">
      <div className="about-copy">
        <Butterfly />
        <p className="about-label">The story behind the charms</p>
        <h1>More than<br /><em>just jewelry.</em></h1>
        <p>Little expressions of personality, love and everything that makes you unique.</p>
        <p className="about-signature">Crafted with Love. Styled with Flair.</p>
      </div>
      <img src="/image13.png" width="1254" height="1254" fetchPriority="high" decoding="async"
        alt="Silver charm bracelet with a pink butterfly beside a FlairCharmz thank-you card" />
    </section>
  );
}

function Beginnings() {
  return (
    <section className="container-custom about-split about-origin">
      <div className="about-frame">
        <img src="/image3.jpg" width="1680" height="2240" loading="lazy" decoding="async"
          alt="Pearls, gold chains, charms and jewelry-making scissors arranged on silk" />
      </div>
      <div className="about-copy">
        <p className="about-label">Where it all began</p>
        <h2>A little passion.<br /><em>A lot of heart.</em></h2>
        <p>FlairCharmz began with a love for the little things &mdash; beautiful beads, delicate charms, unexpected colors and the joy of creating something personal.</p>
        <p>What starts as individual pieces becomes something much more meaningful when brought together with imagination and care.</p>
        <p>We believe jewelry should be more than an accessory. It should reflect your personality, carry your memories and celebrate the details that make you different.</p>
      </div>
    </section>
  );
}

function Making() {
  return (
    <section className="about-making">
      <div className="container-custom">
        <p className="about-label">The art of making</p>
        <h2>From little pieces to <em>lasting memories.</em></h2>
        <ol>
          {stages.map(([Icon, title, description], index) => (
            <li key={title}>
              <Icon size={32} strokeWidth={1.25} aria-hidden="true" />
              <h3><span>0{index + 1} &mdash; </span>{title}</h3>
              <p>{description}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

function Personality() {
  return (
    <section className="container-custom about-split about-personality">
      <div className="about-copy">
        <p className="about-label">Our design philosophy</p>
        <h2>Every piece has<br /><em>a personality.</em></h2>
        <p>Some days call for something soft and romantic. Others deserve a little sparkle, a bold detail or something beautifully understated. We believe there is room for every version of you.</p>
      </div>
      <div className="about-collage">
        {styles.map(([label, src, width, height, alt]) => (
          <figure key={label}>
            <img src={src} width={width} height={height} alt={alt} loading="lazy" decoding="async" />
            <figcaption>{label}</figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}

function CustomDesign() {
  return (
    <section className="about-design">
      <div className="container-custom about-split">
        <div className="about-copy">
          <p className="about-label">Where tradition meets imagination</p>
          <h2>Your imagination.<br /><em>Our craftsmanship.</em></h2>
          <p>We believe creativity has no limits. That's why FlairCharmz brings together the personal touch of handcrafted jewelry and the possibilities of modern design technology.</p>
          <p>Describe the bracelet you imagine, explore your design in 3D and create something that feels entirely yours.</p>
        </div>
        <div className="about-steps">
          <Butterfly />
          <ol>
            <li><span>01.</span> Imagine your design.</li>
            <li><span>02.</span> Explore and personalize it in 3D.</li>
            <li><span>03.</span> Place your custom order.</li>
          </ol>
          <Link className="about-button" to="/configurator">
            Design Your Own <ArrowRight aria-hidden="true" size={18} />
          </Link>
        </div>
      </div>
    </section>
  );
}

function Mission() {
  return (
    <section className="container-custom about-mission">
      <p className="about-label">What we believe</p>
      <h2>To make individuality <em>beautiful.</em></h2>
      <p>To create meaningful jewelry that celebrates individuality, encourages creativity and transforms little details into personal expressions worth treasuring.</p>
      <p className="about-signature">Because the most beautiful jewelry is the kind that feels like you.</p>
      <div className="about-seal">
        <img src="/iconcircle.png" width="679" height="726" alt="" loading="lazy" decoding="async" />
      </div>
    </section>
  );
}

function Discover() {
  return (
    <section className="about-discover">
      <div className="container-custom about-split">
        <img src="/image7.jpg" width="1080" height="1080" loading="lazy" decoding="async"
          alt="Pearl necklace draped across ivory lace with pink roses and lavender" />
        <div className="about-copy">
          <h2>Find a little piece<br /><em>of yourself.</em></h2>
          <p>From delicate everyday details to charms that carry a little meaning, discover something that feels unmistakably yours.</p>
          <div className="about-actions">
            <Link className="about-button" to="/shop">
              Explore Collections <ArrowRight aria-hidden="true" size={18} />
            </Link>
            <Link className="about-link" to="/configurator">
              Create Your Own <ArrowRight aria-hidden="true" size={18} />
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}

export default function About() {
  return (
    <div className="about-page">
      <StoryHero />
      <Beginnings />
      <Making />
      <Personality />
      <CustomDesign />
      <Mission />
      <Discover />
    </div>
  );
}
