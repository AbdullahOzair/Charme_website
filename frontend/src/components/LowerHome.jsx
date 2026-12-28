import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Heart, Gem, Gift, HandHeart } from 'lucide-react';
import { contactAPI } from '../services/api';
import './lowerHome.css';

const gifts = [
  ['For Your Person', 'A little piece of you, for someone special.', 'Explore Gifts',
    '/image2.jpg', 'Two bracelets tied with a white ribbon'],
  ['For Special Moments', 'Make beautiful memories even more meaningful.', 'Find Something Special',
    '/image9.jpg', 'A bracelet resting on a ribbon-wrapped gift box'],
  ['Just Because', 'Because you deserve little beautiful things too.', 'Treat Yourself',
    '/image6.jpg', 'Delicate gold bracelets nestled among white flowers'],
];

const promises = [
  [Heart, 'Handcrafted with Love', 'Care in every little detail.'],
  [Gem, 'Uniquely Yours', 'Jewelry that feels like you.'],
  [Gift, 'Meaningful Gifting', 'Little treasures for special moments.'],
  [HandHeart, 'Personal Care', 'A thoughtful experience, from start to finish.'],
];

const diary = [
  ['/image4.jpg', 'Pink beaded bracelets on folded pink silk', '/image4-960.jpg'],
  ['/image5.jpg', 'Pearls and delicate chains scattered over satin'],
  ['/image8.jpg', 'Pastel bracelets resting on a white seashell'],
  ['/image10.jpg', 'A fine butterfly necklace on blush satin'],
  ['/image11.jpg', 'A celestial bracelet with pearls on midnight blue fabric'],
  ['/image12.jpg', 'Colorful beads inside an iridescent shell'],
];

function Photo({ src, alt, smaller, className }) {
  return (
    <img className={className} src={src} alt={alt} loading="lazy" decoding="async"
      srcSet={smaller ? smaller + ' 1x, ' + src + ' 2x' : undefined} />
  );
}

function BrandStory() {
  return (
    <section className="fc-story">
      <div className="container-custom fc-split">
        <div className="fc-collage">
          <Photo src="/image1.jpg" alt="Pink and clear bead bracelets with butterfly charms on silk" />
          <Photo src="/image3.jpg" smaller="/image3-720.jpg" alt="Pearls, charms and jewelry-making tools" />
          <Photo src="/image13.png" smaller="/image13-720.jpg" alt="Silver and pink charm bracelet on a FlairCharmz thank-you card" />
        </div>
        <div className="fc-copy">
          <img className="fc-mark" src="/icon3.png" alt="" width="68" height="73" loading="lazy" />
          <p className="fc-label">Our little world</p>
          <h2>Little details.<br /><em>Endless meaning.</em></h2>
          <p>Jewelry is more than something you wear. It's a little piece of your personality, a memory you carry, or a feeling you want to keep close.</p>
          <p>At FlairCharmz, every bead, every charm and every little detail comes together to celebrate what makes you, you.</p>
          <p className="fc-signature">Crafted with love. Styled with flair.</p>
          <Link className="fc-link" to="/about">Discover Our Story <ArrowRight aria-hidden="true" /></Link>
        </div>
      </div>
    </section>
  );
}

function GiftingEditorial() {
  return (
    <section className="fc-gifts">
      <div className="container-custom">
        <header>
          <p className="fc-label">A little something special</p>
          <h2>Little Things, <em>Big Meanings</em></h2>
          <p>For the people, memories and moments worth keeping close.</p>
        </header>
        <div className="fc-gift-grid">
          {gifts.map(([title, text, action, src, alt]) => (
            <Link to="/shop" key={title}>
              <div className="fc-frame"><Photo src={src} alt={alt} /></div>
              <h3>{title}</h3>
              <p>{text}</p>
              <span className="fc-link">{action} <ArrowRight aria-hidden="true" /></span>
            </Link>
          ))}
        </div>
      </div>
    </section>
  );
}

function BrandPromise() {
  return (
    <section className="fc-promise">
      <div className="container-custom">
        <h2>Made with You in Mind</h2>
        <div className="fc-values">
          {promises.map(([Icon, title, text]) => (
            <div key={title}>
              <Icon aria-hidden="true" strokeWidth={1.3} size={27} />
              <h3>{title}</h3>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function CharmDiaries() {
  return (
    <section className="fc-diaries">
      <div className="container-custom">
        <header>
          <p className="fc-label">The world of FlairCharmz</p>
          <h2>The Charm <em>Diaries</em></h2>
          <p>Little treasures, beautiful details, and glimpses into our world.</p>
        </header>
        <div className="fc-mosaic">
          {diary.map(([src, alt, smaller]) => (
            <div key={src} className="fc-frame"><Photo src={src} alt={alt} smaller={smaller} /></div>
          ))}
        </div>
        <Link to="/shop" className="fc-link">Explore All Collections <ArrowRight aria-hidden="true" /></Link>
      </div>
    </section>
  );
}

function CharmClub() {
  const [status, setStatus] = useState('idle');
  async function submit(event) {
    event.preventDefault();
    if (status === 'sending') return;
    const email = event.currentTarget.elements.email.value.trim();
    setStatus('sending');
    try {
      const { data } = await contactAPI.sendMessage({
        name: 'Charm Club', email, subject: 'Charm Club newsletter request',
        message: 'Please add this email address to the FlairCharmz newsletter.',
      });
      setStatus(data.success ? 'sent' : 'error');
    } catch {
      setStatus('error');
    }
  }

  return (
    <section className="fc-club">
      <div className="fc-copy">
        <p className="fc-label">The Charm Club</p>
        <h2>You've found<br /><em>your circle.</em></h2>
        <p>Be the first to discover new charms, beautiful collections, little surprises and a touch of magic in your inbox.</p>
        {status !== 'sent' && (
          <form onSubmit={submit} aria-busy={status === 'sending'}>
            <input aria-label="Your email address" name="email" type="email" autoComplete="email"
              placeholder="Your email address" required maxLength={254} disabled={status === 'sending'} />
            <button type="submit" disabled={status === 'sending'}>
              {status === 'sending' ? 'Sending...' : 'Count Me In'} <ArrowRight aria-hidden="true" />
            </button>
          </form>
        )}
        <div role="status">
          {status === 'sent' && 'Thank you! Your newsletter request has been sent.'}
          {status === 'error' && 'We could not send your request. Please check your email and try again.'}
        </div>
      </div>
      <Photo src="/image7.jpg" alt="Pearl jewelry on lace with pink roses and satin ribbon" />
    </section>
  );
}

export default function LowerHome() {
  return (
    <div className="fc-editorial">
      <BrandStory />
      <GiftingEditorial />
      <BrandPromise />
      <CharmDiaries />
      <CharmClub />
    </div>
  );
}
