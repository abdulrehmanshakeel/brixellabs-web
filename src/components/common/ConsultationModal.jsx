import React from 'react';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import {
  faXmark,
  faCalendarDays,
  faArrowUpRightFromSquare,
  faShieldHalved,
  faClock,
  faVideo
} from '@fortawesome/free-solid-svg-icons';

const CAL_BOOKING_URL = 'https://cal.com/brixellabs-mqdv2z';

export const ConsultationModal = ({ isOpen, onClose }) => {
  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md animate-fadeIn"
      onClick={onClose}
    >
      <div
        className="relative w-full max-w-md rounded-2xl p-6 sm:p-8 border border-slate-700/80 shadow-2xl bg-[#030e1a]/95 backdrop-blur-xl text-center"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Close Button */}
        <button
          onClick={onClose}
          aria-label="Close consultation dialog"
          className="absolute top-4 right-4 p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800/60 transition-colors cursor-pointer"
        >
          <FontAwesomeIcon icon={faXmark} className="w-4 h-4" />
        </button>

        {/* Calendar Icon Badge */}
        <div className="w-14 h-14 mx-auto mb-5 rounded-2xl bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center text-cyan-300 shadow-[0_0_25px_rgba(0,240,255,0.2)]">
          <FontAwesomeIcon icon={faCalendarDays} className="w-6 h-6" />
        </div>

        <h3 className="text-xl sm:text-2xl font-bold text-white tracking-tight">
          Schedule a Free Consultation
        </h3>

        <p className="text-sm text-slate-300 mt-2 leading-relaxed">
          Pick a convenient time slot directly on Cal.com to discuss your project with our engineers.
        </p>

        {/* Quick Call Details */}
        <div className="flex flex-wrap items-center justify-center gap-4 my-6 text-xs text-slate-300">
          <span className="inline-flex items-center gap-1.5">
            <FontAwesomeIcon icon={faClock} className="text-cyan-400" />
            <span>30-Min Session</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <FontAwesomeIcon icon={faVideo} className="text-cyan-400" />
            <span>Live Video Call</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <FontAwesomeIcon icon={faShieldHalved} className="text-cyan-400" />
            <span>100% Confidential</span>
          </span>
        </div>

        {/* Direct Cal.com Booking Button */}
        <a
          href={CAL_BOOKING_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="btn-primary w-full flex items-center justify-center gap-2.5 no-underline"
        >
          <FontAwesomeIcon icon={faCalendarDays} className="w-4 h-4" />
          <span>Book on Cal.com</span>
          <FontAwesomeIcon icon={faArrowUpRightFromSquare} className="w-3.5 h-3.5" />
        </a>

        <a
          href={CAL_BOOKING_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-block mt-3 text-xs font-mono text-cyan-400 hover:text-cyan-300 underline break-all"
        >
          cal.com/brixellabs-mqdv2z
        </a>

        <p className="text-[11px] text-slate-400 mt-5">
          Free discovery call · No sales pressure · Direct with engineers
        </p>
      </div>
    </div>
  );
};

export default ConsultationModal;
